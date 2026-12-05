"""Controlled offline contracts for the published XML comparison."""
from __future__ import annotations

from collections import Counter
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crawler import Claim, Response, inspect_response
from markup_audit import audit_markup
from experiments import kubernetes_sitemap_hreflang as capture
from experiments import kubernetes_sitemap_hreflang_review as review

AVAILABLE=all(importlib.util.find_spec(name) for name in ("lxml","protego","httpx"))
A=capture.BASE+"/docs/"
B=capture.BASE+"/de/docs/"
C=capture.BASE+"/fr/docs/"


def index():
    return ('<sitemapindex xmlns="'+capture.SM+'">'+
            ''.join('<sitemap><loc>'+u+'</loc></sitemap>' for u in capture.CHILDREN)+
            '</sitemapindex>').encode()


def urlset(rows):
    return ('<urlset xmlns="'+capture.SM+'" xmlns:xhtml="'+capture.XHTML+'">'+
        ''.join('<url><loc>'+u+'</loc>'+''.join(
            '<xhtml:link rel="alternate" hreflang="'+l+'" href="'+v+'"/>' for l,v in alts)
            +'</url>' for u,alts in rows)+'</urlset>').encode()


class KubernetesSitemapTests(unittest.TestCase):
    def test_narrow_url_oracle_preserves_utf8_encoded_path(self):
        u=capture.BASE+"/zh-cn/%E4%B8%AD%E6%96%87/"
        self.assertEqual(capture.normalized(u),u)
        for bad in ("/a%2Fb","/a%20b","/a%00","/a%ZZ","/a%FF",
                    "/a%2e%2e","/a?b","/a#b","/../a","/a b"):
            with self.subTest(path=bad),self.assertRaises((ValueError,UnicodeError)):
                capture.normalized(capture.BASE+bad)
        with self.assertRaises(ValueError):
            capture.normalized("https://example.test/a")

    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_xml_namespace_and_occurrence_identity(self):
        data=urlset([(A,[("en",A),("de",B),("de",B)]),(A,[])])
        self.assertEqual(capture.reference(data,"urlset"),([A,A],[(A,"en",A),(A,"de",B),(A,"de",B)]))
        for bad in (b'<!DOCTYPE urlset [<!ENTITY x "test">]><urlset/>',
                    b'<urlset xmlns="urn:other"/>'):
            with self.assertRaises(ValueError):capture.reference(bad,"urlset")

    def test_sitemap_only_graph_unknown_status_and_negative_return(self):
        rows={A:[(capture.CHILDREN[0],"en",A),(capture.CHILDREN[0],"de",B),
                 (capture.CHILDREN[0],"fr",C),(capture.CHILDREN[0],"de",B)],
              B:[(capture.CHILDREN[1],"de",B)],C:[(capture.CHILDREN[1],"en",A)]}
        edges=[]
        for u,alts in rows.items():
            for sitemap,lang,href in alts:
                edges.append({"source":sitemap,"source_kind":"sitemap","relation":"sitemap_alternate",
                              "raw":href,"target":href,"context":{"page":u,"lang":lang}})
        actual={p["url"]:p for p in audit_markup({},edges)["hreflang"]["pages"]}
        for u in rows:self.assertEqual(review.actual_graph(actual[u]),review.expected_graph(u,rows))
        a=review.expected_graph(A,rows)
        self.assertEqual(len(a["duplicates"]),1)
        self.assertEqual(Counter((r[5],r[6]) for r in a["annotations"].elements()),
                         {("self","self"):1,("unavailable","not_observed"):2,("observed","observed"):1})
        self.assertTrue(all(r[7:10]==("unobserved",None,None) for r in a["annotations"]))

    @unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
    def test_continuation_binds_source_and_does_not_refetch_maps(self):
        import httpx
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            b=Path(tmp);first=b/"initial";first.mkdir()
            robots=("User-agent: *\nDisallow:\nSitemap: "+capture.INDEX+"\n").encode()
            source_docs=[(capture.ROBOTS,robots,"text/plain"),(capture.INDEX,index(),"application/xml"),
                         (capture.CHILDREN[0],urlset([(A,[("en",A),("de",B)])]),"application/xml")]
            m={"agent":capture.AGENT,"attempts":[x[0] for x in source_docs],"responses":[],
               "complete":False,"halt":"ValueError: unsupported XML URL shape","bytes":sum(len(x[1]) for x in source_docs)}
            for i,(u,data,mime) in enumerate(source_docs):
                name=f"response-{i}.body";(first/name).write_bytes(data)
                m["responses"].append({"url":u,"status":200,"headers":{"content-type":[mime]},
                      "file":name,"bytes":len(data),"sha256":capture.digest(data)})
            capture.dump(first/"manifest.json",m)
            original=(first/"manifest.json").read_bytes()
            seen=[]
            real_client=httpx.Client
            def handler(req):
                u=str(req.url);seen.append(u)
                if u==capture.ROBOTS:return httpx.Response(200,content=robots,headers={"content-type":"text/plain"})
                if u==capture.CHILDREN[1]:return httpx.Response(200,content=urlset([(B,[("de",B),("en",A)])]),headers={"content-type":"application/xml"})
                raise AssertionError("unexpected network scope")
            def factory(**kw):return real_client(transport=httpx.MockTransport(handler),**kw)
            second=b/"continued"
            with patch.object(httpx,"Client",side_effect=factory),patch.object(capture.time,"sleep",return_value=None):
                capture.capture(second,first)
            self.assertEqual(seen,[capture.ROBOTS,capture.CHILDREN[1]])
            self.assertEqual((first/"manifest.json").read_bytes(),original)
            summary=review.run(first,second,b/"review")
            self.assertEqual(summary["differences"],0)
            self.assertEqual(summary["actual_requests"],5)
            self.assertEqual(summary["reciprocal_undirected_pairs"],1)
            self.assertEqual(summary["sitemap_target_states"],{"UNKNOWN":2})
            # A rate/access failure cannot qualify as the local oracle halt.
            m["halt"]="ValueError: unaccepted HTTP status 429"
            capture.dump(first/"manifest.json",m)
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")),self.assertRaisesRegex(ValueError,"not an eligible"):
                capture.capture(b/"denied",first)


if __name__=="__main__":
    unittest.main()
