"""Offline contracts for literal markup and saved graph review."""
from collections import Counter
import unittest
try:
    from scrapy.http import HtmlResponse
    from protego import Protego
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

if AVAILABLE:
    from experiments import govuk_markup_replay as m
    from crawler import Claim, Response, inspect_response


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class GovUKMarkupTests(unittest.TestCase):
    def test_literal_json_types_and_context(self):
        body='{"@context":{"@type":"NotANode"},"@type":["Article","Thing"],"nested":[{"@type":"Person"},{"@type":"Article"}]}'
        self.assertEqual(m.script_projection(body),{"valid_json":True,"root_kind":"object","types":["Article","Person","Thing"]})
        self.assertEqual(m.script_projection('[{"@type":"A"},1]'),{"valid_json":True,"root_kind":"array","types":["A"]})
        self.assertEqual(m.script_projection('1'),{"valid_json":True,"root_kind":"other","types":[]})
        for invalid in ('{"x":NaN}','{','Infinity'):
            self.assertEqual(m.script_projection(invalid),{"valid_json":False,"root_kind":None,"types":[]})

    def test_markup_scope_occurrences_and_saved_evidence(self):
        url="https://www.gov.uk/guidance/sample"
        target="https://www.gov.uk/guidance/sample-fr"
        source=f'''<!doctype html><html><head><title>Example</title>
<link rel="alternate" hreflang="fr" href="{target}">
<link rel="ALTERNATE stylesheet" hreflang="fr" href="{target}">
<link rel="alternate" hreflang="en" href="{url}">
<script type="application/ld+json">{{"@type":"Article"}}</script>
<script type="application/ld+json; charset=utf-8">[{{"@type":"Person"}}]</script>
<script type="application/ld+json">{{bad</script>
<script type="application/json">{{"@type":"NotLD"}}</script>
</head><body><h1>Example</h1><template><script type="application/ld+json">{{"@type":"Hidden"}}</script>
<link rel="alternate" hreflang="x-default" href="https://example.org/"></template></body></html>'''
        b=source.encode()
        h={"content-type":"text/html; charset=utf-8"}
        reference=m.independent_markup(url,b,h)
        self.assertEqual(reference[1],Counter({("fr",target):2,("en",url):1}))
        self.assertEqual(len(reference[0]),3)
        obs=inspect_response(Claim(1,"page",url,1,"govuk"),Response(200,b,h))
        self.assertEqual(m.stored_markup(obs.data),reference)

    def test_saved_graph_and_terminal_error_replay(self):
        import contextlib
        import io
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        import httpx
        import test_govuk_p2_batch as batch_tests
        from experiments import govuk_p2_batch as batch
        from experiments import govuk_http_errors_replay as errors
        helper=batch_tests.GovUKBatchTests()
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            manifest,h,rows=helper.manifest(tmp)
            root=Path(tmp)/"capture"
            seen=[]
            blocked=rows[0]["url"].split("www.gov.uk",1)[1]
            fake=helper.fake_client(seen,blocked=blocked,redirect=rows[1]["url"],missing=rows[2]["url"])
            with patch.object(httpx,"Client",side_effect=fake),patch.object(batch,"INTERVAL",0):
                batch.collect(root,rows,h,12)
            replay=Path(tmp)/"replay"
            with patch.object(httpx,"Client",side_effect=AssertionError("offline only")):
                batch.replay(root,replay,rows,h)
                result=m.run(root,replay,manifest,h,Path(tmp)/"markup",1,replay)
                e=errors.run(root,manifest,h,Path(tmp)/"errors",1)
            self.assertEqual(result["counts"]["prior_pages_unchanged"],9)
            self.assertEqual(result["counts"]["non_200"],2)
            self.assertEqual(result["counts"]["blocked"],1)
            self.assertEqual(result["fields"]["json_ld_script_projection:match"],9)
            self.assertEqual(result["differences"],0)
            self.assertEqual(e["saved_http_errors"],1)
            self.assertEqual(e["statuses"],{"404":1})
            self.assertEqual(e["fixture_attempts"],2)


if __name__=="__main__":
    unittest.main()
