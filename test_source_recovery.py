"""Targeted recovery of source HTML observed on diverse archived pages."""
import unittest
from crawler import Claim,Response,inspect_response,PageParser
from content_audit import inspect_content
from findings import collect,FAIL
from audit import audit_report

SITE="https://fixture.test/"
def inspect(body,mime="text/html",resources=True):
    return inspect_response(Claim(1,"page",SITE,1,"fixture"),Response(200,body.encode("utf-8"),{"content-type":mime+"; charset=utf-8"}),resources=resources)
class RecoveryTests(unittest.TestCase):
    def test_html_cdata_bogus_comment_recovers_following_tags(self):
        body="""<!doctype html><html><head><title>Forum</title></head><body>
<![CDATA[><main><h1>Discussion</h1><p>Real forum body</p>
<a href="/thread">Thread</a><img src="/photo.png"><h2>Reply</h2>
<script type="application/ld+json">{"@type":"Article"}</script>
</main>]]></body></html>"""
        o=inspect(body);self.assertEqual(o.reason,"html")
        self.assertEqual(o.data["h1"],["Discussion"])
        self.assertEqual(o.data["content"]["h2"]["count"],1)
        self.assertEqual(o.data["content"]["images"]["count"],1)
        self.assertEqual(o.data["content"]["images"]["alt_missing"],1)
        self.assertGreater(o.data["content"]["text"]["word_count"],0)
        self.assertEqual([x.target for x in o.references if x.relation=="link"],[SITE+"thread"])
        self.assertEqual([x.target for x in o.references if x.relation=="resource"],[SITE+"photo.png"])
        self.assertIn("Article",o.data["markup"]["json_ld"]["types"])
    def test_preserve_foreign_and_xml_cdata(self):
        foreign="""<html><body><svg><![CDATA[<a href="/fake">not a link</a><img src="/fake.png">]]></svg>
<math><![CDATA[<h1>not a heading</h1>]]></math>
<svg/><![CDATA[><h1>Actual</h1><a href="/real">Real</a>]]></body></html>"""
        o=inspect(foreign)
        self.assertEqual([x.target for x in o.references if x.relation=="link"],[SITE+"real"])
        self.assertEqual(o.data["h1"],["Actual"]);self.assertEqual(o.data["content"]["images"]["count"],0)
        x=inspect('<html><body><![CDATA[<a href="/fake">Fake</a>]]><a href="/real">Real</a></body></html>',"application/xhtml+xml")
        self.assertEqual([r.target for r in x.references if r.relation=="link"],[SITE+"real"])
    def test_cdata_literal_in_script_does_not_become_markup(self):
        o=inspect('<script>const s=\'<![CDATA[><a href="/fake">Fake</a>]]>\';</script><a href="/real">Real</a>')
        self.assertEqual([x.target for x in o.references if x.relation=="link"],[SITE+"real"])
    def test_present_empty_href_is_not_absent(self):
        o=inspect('<head><link rel="canonical" href><base href="/base/"></head><body><a href>One</a><a href="">Two</a><a>Absent</a></body>')
        links=[r for r in o.references if r.relation=="link"]
        self.assertEqual([r.raw for r in links],["",""])
        self.assertEqual([r.target for r in links],[SITE+"base/"]*2)
        self.assertEqual(o.data["canonical_evidence"][0]["raw"],"")
        self.assertEqual(o.data["canonical_evidence"][0]["target"],"")
        self.assertTrue(o.data["canonical_evidence"][0]["applicable"])
    def test_heading_start_and_mismatched_end(self):
        o=inspect('<h1>Start</h2><p>Date outside</p><h1><div>Title<h4>Subtitle</h4>Tail</div></h1><h1>One<h1>Two</h1>')
        self.assertEqual(o.data["h1"],["Start","TitleSubtitleTail","One","Two"])
        c=inspect_content('<h2>Heading</h3><p>Outside</p><h2><div>Inside<h4>Sub</h4>End</div></h2>',SITE)
        self.assertEqual([x["value"] for x in c["h2"]["values"]],["Heading","InsideSubEnd"])
    def test_foreign_scope_reset_and_chunked_declaration(self):
        p=PageParser();p.feed('<svg>');p.reset()
        # PageParser.reset resets tokenizer, not observations; a fresh parser
        # should recover a split declaration without dropping the body.
        p=PageParser();p.feed('<![CDATA[');p.feed('><h1>Recovered</h1><a href="/real">Real</a>]]>');p.close()
        self.assertEqual(p.observation(SITE).data["h1"],["Recovered"])
        self.assertEqual([r.target for r in p.observation(SITE).references],[SITE+"real"])
