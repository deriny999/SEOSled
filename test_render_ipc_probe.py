"""Bounded lossless IPC codec and source-policy contracts."""
import base64
import unittest
from unittest.mock import patch
import zlib
from experiments import render_ipc_codec_probe as c
from experiments import render_ipc_profile as p

class IPCCodecTests(unittest.TestCase):
    def test_exact_payload_and_raw_fallback(self):
        value={"full_crawl":True,"document":{"url":"https://fixture.test/","body":"A"*10000},
               "assets":[{"url":"https://fixture.test/a.js","type":"script","body":"YWJj"}],
               "script_data_urls":[],"wait_seconds":.75,"text":"\u041f\u0440\u0438\u0432\u0435\u0442"}
        raw=c.raw_packet(value)
        self.assertEqual(c.unpack(raw),value)
        wire=c.pack(raw,True)
        self.assertTrue(wire.startswith(b"Z"))
        self.assertLess(len(wire),len(raw))
        self.assertEqual(c.unpack(wire),value)
        self.assertEqual(c.pack(raw,False),raw)
    def test_truncated_concatenated_or_malformed_frames(self):
        raw=c.raw_packet({"full_crawl":True})
        z=zlib.compress(raw)
        for wire in (b"Z@@\n",b"Z"+base64.b64encode(z[:-2])+b"\n",
                     b"Z"+base64.b64encode(z+z)+b"\n",raw[:-1],b'{"full_crawl":false}\n'):
            with self.assertRaises(ValueError):c.unpack(wire)
    def test_uncompressed_cap_is_not_relaxed(self):
        with patch.object(c,"LIMIT",128):
            raw=c.raw_packet({"full_crawl":True,"body":"a"*1000})
            self.assertEqual(c.pack(raw,True),raw)
            wire=b"Z"+base64.b64encode(zlib.compress(raw))+b"\n"
            self.assertLess(len(wire),128)
            with self.assertRaises(ValueError):c.unpack(wire)
    def test_worker_class_restored_and_original_bounds(self):
        import crawl_render
        original=crawl_render.ReplayBrowser
        for enabled in (False,True):
            with c.browser_variant(enabled):
                self.assertIsNot(crawl_render.ReplayBrowser,original)
                self.assertEqual(crawl_render.ReplayBrowser.LIMIT,original.LIMIT)
            self.assertIs(crawl_render.ReplayBrowser,original)
    def test_profile_rejects_unverified_or_inconsistent_counts(self):
        row={"verified":True,"error":"","wire_bytes":100,"body_base64_bytes":90,
             "same_page_repeated_body_bytes":60,"worker":1,"url":"https://fixture.test/",
             "roundtrip_seconds":1.0,"encode_seconds":.01}
        x=p.summarize([row],[])
        self.assertEqual(x["same_page_repeated_body_bytes"],60)
        self.assertTrue(x["timers_overlap_across_lanes"])
        with self.assertRaises(ValueError):p.summarize([dict(row,verified=False)],[])
        with self.assertRaises(ValueError):p.summarize([dict(row,same_page_repeated_body_bytes=91)],[])
    def test_volatile_request_classifier_is_exact_and_research_only(self):
        from experiments import render_ipc_codec_review as review
        u="https://echarts.apache.org/en/js/vendors/d3-hierarchy@2.0.0/dist/d3-hierarchy.min.js?_=1796577756480"
        v=u[:-1]+"1"
        def row(url,status=None,error="dependency_unavailable",reused=False):
            return [[(url,"render_asset",status,error,reused),1]]
        self.assertEqual(review.classify(review.ROUTE,row(u)),review.classify(review.ROUTE,row(v)))
        self.assertNotEqual(review.classify("other",row(u)),review.classify("other",row(v)))
        for kwargs in ({"status":200,"error":""},{"error":"timeout"},{"reused":True}):
            self.assertNotEqual(review.classify(review.ROUTE,row(u,**kwargs)),review.classify(review.ROUTE,row(v,**kwargs)))
        self.assertNotEqual(review.classify(review.ROUTE,row(u+"&x=1")),review.classify(review.ROUTE,row(v+"&x=1")))

if __name__=="__main__":unittest.main()
