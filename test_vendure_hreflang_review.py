"""Independent Link-header and multilingual graph comparison contracts."""
from collections import Counter
import importlib.util
import unittest

from crawler import Claim,Response,inspect_response
from markup_audit import audit_markup
from experiments.vendure_hreflang_review import BASE,header_rows,target,expected,actual,native_rows


class VendureHreflangReviewTests(unittest.TestCase):
    def test_repeated_header_fields_and_quoted_commas(self):
        a=BASE+"/en/product/a"
        b=BASE+"/de/product/a"
        h='<'+a+'>; rel="alternate"; hreflang="en", <'+b+'>; rel="alternate"; hreflang="de"'
        self.assertEqual(header_rows([h,h+', </font.woff2>; rel=preload; title="a,b"']),
                         [("http_link","en",a,None,None),("http_link","de",b,None,None)]*2)

    def test_unsupported_context_or_syntax_fails_closed(self):
        for h in ('</a>; rel="alternate"; hreflang="en"; anchor="/elsewhere"',
                  '</a>; rel="alternate"; hreflang',
                  '</a>; rel="alternate"; hreflang="en",',
                  'not-a-link'):
            with self.subTest(header=h),self.assertRaises(ValueError):
                header_rows([h])
        for v in ("https://example.test/en","/de/a#fragment","/de/a%2fother"):
            with self.assertRaises(ValueError):target(BASE+"/en",v)

    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_mixed_methods_reciprocity_body_and_unknown(self):
        from experiments.vendure_hreflang_review import reference
        a,b,c,d=(BASE+x for x in ("/en","/de","/en?sort=price","/unobserved"))
        refs={};pages={}
        cases={
          a:([("en",a),("de",b),("x-default",d)],
             '<link rel="alternate" hreflang="de" href="'+c+'">'),
          b:([("de",b),("en",a)],""),
          c:([("en",a),("de",b)],"")}
        for u,(rows,body_link) in cases.items():
            body=('<html><head><title>Page</title></head><body><h1>Page</h1>'+body_link+'</body></html>').encode()
            headers={"content-type":("text/html; charset=utf-8",),
                     "link":tuple('<'+href+'>; rel="alternate"; hreflang="'+lang+'"' for lang,href in rows)}
            o=inspect_response(Claim(1,"page",u,1,"fixture"),Response(200,body,{k:", ".join(v) for k,v in headers.items()},header_lines=headers))
            pages[u]={"url":u,"kind":"page","state":"done","reason":"html","http_status":200,"observation":o.data}
            refs[u]=reference(u,body,headers)
            self.assertEqual(Counter(native_rows(pages[u])),Counter(refs[u]))
        got={r["url"]:r for r in audit_markup(pages,[])["hreflang"]["pages"]}
        for u in refs:self.assertEqual(actual(got[u]),expected(u,refs)[0])
        e,r=expected(a,refs)
        self.assertEqual(r[(a,b,"de","http_link")],"PASS")
        self.assertEqual(r[(a,c,"de","html")],"UNKNOWN")
        self.assertEqual(r[(a,d,"x-default","http_link")],"UNKNOWN")
        self.assertEqual(expected(c,refs)[1][(c,a,"en","http_link")],"FAIL")
        self.assertFalse(e["conflicts"])

    def test_duplicate_finding_precedence(self):
        a,b=BASE+"/en",BASE+"/de"
        yes=("html","de",b,"de",b,True,False)
        no=("html","de",b,"de",b,False,True)
        # The same identity can have an applicable and inapplicable
        # occurrence. Missing observed return must not be overwritten.
        _,rules=expected(a,{a:[yes,no],b:[]})
        self.assertEqual(rules[(a,b,"de","html")],"FAIL")


if __name__=="__main__":
    unittest.main()
