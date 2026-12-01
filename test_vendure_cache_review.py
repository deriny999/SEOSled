"""Fast offline contracts for the real transport cache experiment."""
import unittest
from crawler import Response
from experiments import vendure_cache_review as lab

class VendureCacheReviewTests(unittest.TestCase):
    def test_cached_public_assets_and_zero_freshness_remain_distinct(self):
        a=lab.BASE+"/_next/static/a.js"
        b=lab.BASE+"/logo.svg"
        assets={a:Response(200,b"const a=1;",{"content-type":"application/javascript"}),
                b:Response(200,b"<svg/>",{"content-type":"image/svg+xml"})}
        rows={a:{"headers":{"content-type":"application/javascript","cache-control":"public, max-age=31536000, immutable"}},
              b:{"headers":{"content-type":"image/svg+xml","cache-control":"public, max-age=0"}}}
        events=[{"url":u,"task_id":i,"attempt":1} for i in range(1,4) for u in (a,b)]
        off=lab.run_case(assets,rows,events,False)
        on=lab.run_case(assets,rows,events,True)
        self.assertEqual(off["mock_requests"],6)
        self.assertEqual(on["mock_requests"],4)
        self.assertEqual(on["reused_observations"],2)
        self.assertEqual(off["projection_sha256"],on["projection_sha256"])

    def test_cookie_and_private_response_never_reused(self):
        u=lab.BASE+"/script.js"
        assets={u:Response(200,b"const a=1;",{"content-type":"application/javascript"})}
        events=[{"url":u,"task_id":i,"attempt":1} for i in range(1,4)]
        for headers in ({"cache-control":"private, max-age=30"},
                        {"cache-control":"public, max-age=30","set-cookie":"fixture-cookie-present"},
                        {"cache-control":"public, max-age=30","vary":"Cookie"}):
            with self.subTest(headers=headers):
                rows={u:{"headers":{"content-type":"application/javascript",**headers}}}
                result=lab.run_case(assets,rows,events,True)
                self.assertEqual(result["mock_requests"],3)
                self.assertEqual(result["reused_observations"],0)

if __name__=="__main__":unittest.main()
