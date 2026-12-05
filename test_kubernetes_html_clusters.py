"""Independent cluster selection, receipt and mixed-method contracts."""
from collections import Counter
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from crawler import Claim,Response,inspect_response
from markup_audit import audit_markup
from experiments import kubernetes_html_clusters as capture
from experiments import kubernetes_html_cluster_review as review
from experiments.kubernetes_sitemap_hreflang import BASE,ROBOTS,INDEX,CHILDREN,SM,XHTML

A=BASE+"/docs/concepts/a/"
B=BASE+"/de/docs/concepts/a/"
C=BASE+"/docs/tasks/b/"
D=BASE+"/de/docs/tasks/b/"
E=BASE+"/docs/tutorials/c/"
F=BASE+"/de/docs/tutorials/c/"
UNKNOWN=BASE+"/fr/docs/concepts/a/"
AVAILABLE=all(importlib.util.find_spec(x) for x in ("httpx","protego","lxml"))


def xml(rows):
    return ('<urlset xmlns="'+SM+'" xmlns:xhtml="'+XHTML+'">'+''.join(
        '<url><loc>'+u+'</loc>'+''.join('<xhtml:link rel="alternate" hreflang="'+l+'" href="'+v+'"/>' for l,v in alts)+'</url>'
        for u,alts in rows)+'</urlset>').encode()


class KubernetesHtmlClusterTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_selects_only_mutual_listed_pairs(self):
        docs={CHILDREN[0]:(xml([(A,[("de",B)]),(C,[("de",D)]),(E,[("de",F)])]),{}),
              CHILDREN[1]:(xml([(B,[("en",A)]),(D,[("en",C)]),(F,[("en",A)])]),{})}
        result=capture.selection(docs,2)
        self.assertEqual(result,[{"group":"concepts","en":A,"de":B},{"group":"tasks","en":C,"de":D}])
        with self.assertRaisesRegex(ValueError,"sample population"):capture.selection(docs,3)

    @unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
    def test_capture_scope_and_stop_on_rate(self):
        import httpx
        p={"maps":{},"lineage":{},"pairs":[{"group":"concepts","en":A,"de":B}]}
        robots=("User-agent: *\nDisallow:\nSitemap: "+INDEX+"\n").encode()
        body=b"<html><head><title>A</title></head><body><h1>A</h1></body></html>"
        real=httpx.Client
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);seen=[]
            def factory(**kw):
                def handler(req):
                    u=str(req.url);seen.append(u)
                    if u==ROBOTS:return httpx.Response(200,content=robots,headers={"content-type":"text/plain"})
                    if u==A:return httpx.Response(200,content=body,headers={"content-type":"text/html; charset=UTF-8"})
                    if u==B:return httpx.Response(429,content=b"rate",headers={"retry-after":"60"})
                    raise AssertionError("unexpected URL")
                return real(transport=httpx.MockTransport(handler),**kw)
            with patch.object(capture,"plan",return_value=p),patch.object(httpx,"Client",side_effect=factory),patch.object(capture.time,"sleep",return_value=None):
                with self.assertRaises(SystemExit):capture.capture(root,root,root/"capture")
                self.assertEqual(seen,[ROBOTS,A,B])
                m=json.loads((root/"capture"/"manifest.json").read_text())
                self.assertFalse(m["complete"])
                self.assertIn("429",m["halt"])
                self.assertEqual(m["responses"][-1]["status"],429)
                with self.assertRaisesRegex(ValueError,"incomplete capture"):capture.load(root,root,root/"capture")

    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_mixed_methods_and_unobserved_status(self):
        rows={};pages={};edges=[]
        specs={A:[("en",A),("de",B),("fr",UNKNOWN)],B:[("de",B)]}
        for u,alts in specs.items():
            body=('<html><head><title>T</title>'+''.join('<link rel="alternate" hreflang="'+l+'" href="'+v+'">' for l,v in alts)+'</head><body><h1>T</h1></body></html>').encode()
            h={"content-type":["text/html; charset=utf-8"]}
            o=inspect_response(Claim(1,"page",u,1,"test"),Response(200,body,{"content-type":h["content-type"][0]}))
            pages[u]={"url":u,"kind":"page","state":"done","reason":"html","http_status":200,"observation":o.data}
            rows[u]=review.html_reference(u,body,h)
        # B has an XML-only reverse declaration to A. A's unknown
        # French target must remain unavailable, not a broken HTTP URL.
        for u,l,t,mapurl in [(A,"en",A,CHILDREN[0]),(B,"en",A,CHILDREN[1])]:
            rows[u].append(("sitemap",l,t,l,t,None,None,mapurl))
            edges.append({"source":mapurl,"source_kind":"sitemap","relation":"sitemap_alternate","raw":t,"target":t,"context":{"page":u,"lang":l}})
        actual={r["url"]:r for r in audit_markup(pages,edges)["hreflang"]["pages"]}
        statuses={A:200,B:200}
        for u in rows:self.assertEqual(review.actual(actual[u]),review.expected(u,rows,statuses,set(rows))[0])
        graph,rules=review.expected(A,rows,statuses,set(rows))
        self.assertEqual(rules[(A,B,"de","html")],"PASS")
        self.assertEqual(rules[(A,UNKNOWN,"fr","html")],"UNKNOWN")
        returns={r[4]:(r[8],r[9],r[11]) for r in graph["annotations"]}
        self.assertEqual(returns[B],("observed","not_observed",200))
        self.assertEqual(returns[UNKNOWN],("unavailable","unavailable",None))


if __name__=="__main__":
    unittest.main()
