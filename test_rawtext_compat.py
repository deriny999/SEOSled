"""Textarea RCDATA and xmp raw-text recovery on older supported Python."""
import html
import itertools
import os
import tempfile
import time
import unittest
from pathlib import Path

from crawl_render import browser_available
from crawler import Claim, Crawl, Profile, Response, decode_document, inspect_response
from crawl_runner import run_crawl
from test_html_script_source import Events, parse

URL = "https://fixture.test/"
HTML = {"content-type":"text/html; charset=utf-8"}

def coalesce_data(events):
    merged=[]
    for kind,value in events:
        if kind=="data" and merged and merged[-1][0]=="data":
            merged[-1]=("data",merged[-1][1]+value)
        else:
            merged.append((kind,value))
    return merged

class RawTextCompatTests(unittest.TestCase):
    def test_raw_and_rcdata_payload_chunked_and_entities(self):
        raw = '<a href="/ghost">fake</a> &amp;lt; &lt; &#65;'
        for tag in ("textarea","xmp"):
            data = html.unescape(raw) if tag=="textarea" else raw
            expected=[("start",tag),("data",data),("end",tag),("start","p"),("data","real"),("end","p")]
            for end in (f"</{tag}>", f"</{tag.upper()}\t>", f"</{tag}/>", f'</{tag} data-x=">">'):
                doc=f"<{tag}>"+raw+end+"<p>real</p>"
                with self.subTest(tag=tag,end=end):
                    self.assertEqual(parse(doc),expected)
                    self.assertEqual(coalesce_data(parse(doc,chunks=True)),expected)

    def test_unclosed_text_is_not_markup_and_flushed_once(self):
        raw = '<a href="/ghost">fake</a>&amp;'
        for tag in ("textarea","xmp"):
            with self.subTest(tag=tag):
                p=Events()
                p.feed(f"<{tag}>"+raw)
                p.close()
                p.close()
                expected=html.unescape(raw) if tag=="textarea" else raw
                self.assertEqual(p.events,[("start",tag),("data",expected)])
                self.assertEqual(p.rawdata,"")

    def test_false_closing_prefix_remains_text(self):
        for tag in ("textarea","xmp"):
            raw=f'one </{tag}x> two </ {tag}> <a href="/ghost">fake</a>'
            doc=f"<{tag}>"+raw+f"</{tag}><a href='/real'>real</a>"
            events=parse(doc)
            self.assertEqual(events[1],("data",raw))
            self.assertEqual([v for k,v in events if k=="start"],[tag,"a"])

    def test_all_production_extractors_ignore_markup_like_payload(self):
        fake='<a href="/ghost">ghost</a><base href="/wrong/"><meta name="description" content="fake"><link rel="canonical" href="/bad"><img src="/fake.png"><h1>fake</h1><script src="/fake.js"></script>'
        body='<head><title>Real</title><link rel="canonical" href="/"></head><body><textarea>'+fake+'</textarea><xmp>'+fake+'</xmp><h1>Real</h1><a href="/real">real</a></body>'
        obs=inspect_response(Claim(1,"page",URL,1,"fixture"),Response(200,body.encode(),HTML),resources=True)
        self.assertEqual(obs.data["titles"],["Real"])
        self.assertEqual(obs.data["descriptions"],[])
        self.assertEqual(obs.data["h1"],["Real"])
        self.assertEqual(obs.data["canonical"],[URL])
        self.assertEqual([x.raw for x in obs.references if x.relation=="link"],["/real"])
        self.assertFalse([x for x in obs.references if x.relation=="resource"])
        self.assertEqual(obs.data["content"]["images"]["count"],0)

    def test_fake_charset_inside_text_context_is_not_metadata(self):
        source='<textarea><meta charset="windows-1252"></textarea><xmp><meta charset="windows-1252"></xmp><p>caf\u00e9</p>'
        self.assertEqual(decode_document(source.encode("utf-8"),"text/html"),source)

    def test_legacy_extension_does_not_change_xml_or_foreign_scope(self):
        from html_source import _LEGACY_TEXT_TAGS
        if not _LEGACY_TEXT_TAGS:
            self.skipTest("compatibility path not needed on this Python")
        for tag in ("textarea","xmp"):
            doc=f'<{tag}><a href="/x">text</a></{tag}>'
            self.assertIn(("start","a"),parse(doc,html=False))
            self.assertIn(("start","a"),parse("<svg>"+doc+"</svg>"))

    def test_durable_discovery_does_not_request_false_links(self):
        calls=[]
        def fetch(claim,**kw):
            calls.append(claim.url)
            if claim.kind=="robots":
                return Response(404)
            body='<textarea><a href="/ghost">fake</a></textarea><xmp><a href="/ghost2">fake</a></xmp><a href="/real">real</a>' if claim.url==URL else '<title>Real</title>'
            return Response(200,body.encode(),HTML)
        with tempfile.TemporaryDirectory() as d:
            with Crawl(Path(d)/"crawl.sqlite",Profile(URL,request_interval=0,resources=True)) as c:
                result=run_crawl(c,fetch,max_requests=20,deadline=time.monotonic()+15)
                report=c.report()
                self.assertEqual(c.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
                self.assertFalse(c.db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertIsNone(result.stop_reason)
        self.assertEqual(set(calls),{URL+"robots.txt",URL,URL+"real"})
        self.assertEqual(report["counts"]["pending"],0)

    @unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional real Chromium")
    def test_text_context_matrix_against_chromium(self):
        from render_check import _browser_session
        payloads=['text &amp;lt; &lt; &#65;', '<a href="/ghost">x</a><img src="ghost.png">',
                  'one </TAGx> two </ TAG> <b>literal</b>']
        with _browser_session({}) as browser:
            ctx=browser.new_context(offline=True,java_script_enabled=False,service_workers="block",accept_downloads=False)
            try:
                ctx.route("**/*",lambda r:r.abort())
                page=ctx.new_page()
                for tag,payload,closing in itertools.product(("textarea","xmp"),payloads,("</TAG>","</TAG\t>","</TAG/>",'</TAG attr=">">',"")):
                    raw=payload.replace("TAG",tag)
                    close=closing.replace("TAG",tag)
                    body=f'<{tag}>'+raw+close+'<a href="/real">real</a>'
                    with self.subTest(tag=tag,payload=payload,closing=closing):
                        page.set_content(body,wait_until="domcontentloaded",timeout=20000)
                        ref=page.locator(tag).first.text_content()
                        native=[]
                        active=False
                        for kind,value in parse(body):
                            if kind=="start" and value==tag: active=True
                            elif kind=="end" and value==tag: active=False
                            elif kind=="data" and active: native.append(value)
                        self.assertEqual("".join(native),ref)
                        self.assertEqual(page.locator("a").count(),int(bool(close)))
            finally:
                ctx.close()

if __name__=="__main__":
    unittest.main()
