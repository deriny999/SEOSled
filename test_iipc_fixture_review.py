"""Offline evidence and safety contracts for the IIPC experiment adapter."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from experiments.iipc_fixture_review import FixtureResolver, HOST, PORTS, score, verify_fixture_bytes

class IIPCFixtureReviewTests(unittest.TestCase):
    def test_exact_bytes_reject_checkout_filter_conversion(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=root/"case.txt"
            body=b"a\nb\n"
            p.write_bytes(body)
            digest=hashlib.sha1(b"blob 4\0"+body).hexdigest()
            with patch("experiments.iipc_fixture_review.git",return_value=f"100644 {digest} 0\tcase.txt"):
                self.assertEqual(len(verify_fixture_bytes(root)),64)
                p.write_bytes(b"a\r\nb\r\n")
                with self.assertRaisesRegex(ValueError,"fixture bytes changed"):
                    verify_fixture_bytes(root)

    def test_resolved_root_accepts_lexical_dotdot_but_rejects_escape(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"fixture").mkdir()
            (root/"fixture"/"case.txt").write_bytes(b"ok")
            (root/"outside.txt").write_bytes(b"ok")
            lexical=root/"fixture"/".."/"fixture"
            digest=hashlib.sha1(b"blob 2\0ok").hexdigest()
            with patch("experiments.iipc_fixture_review.git",return_value=f"100644 {digest} 0\tcase.txt"):
                self.assertEqual(verify_fixture_bytes(lexical),verify_fixture_bytes(root/"fixture"))
            with patch("experiments.iipc_fixture_review.git",return_value=f"100644 {digest} 0\t../outside.txt"):
                with self.assertRaisesRegex(ValueError,"fixture path or size limit"):
                    verify_fixture_bytes(lexical)

    def test_resolver_is_only_fixture_scope(self):
        self.assertEqual(FixtureResolver().resolve(HOST,PORTS[0]),("8.8.8.8",))
        for host,port in (("elsewhere.test",PORTS[0]),(HOST,80),("localhost",PORTS[0])):
            with self.subTest(host=host,port=port):
                with self.assertRaises(OSError):
                    FixtureResolver().resolve(host,port)

    def test_score_distinguishes_method_status_error_and_extras(self):
        def exp(key,method=None,status=None):
            return SimpleNamespace(key=key,label=key,method=method,status=status)
        case=SimpleNamespace(
            expected=lambda:[exp("/good",status=200),exp("/bad-status",status=200),
                             exp("/post","POST"),exp("/transport-error")],
            unexpected=lambda:[exp("/over")],seeds=lambda:{"/"},
            served_paths=lambda:{"/"},root={},robots="",
            owns=lambda key:key.startswith("/"))
        report={"attempts":[{"url":"/good","http_status":200,"error":""},
                            {"url":"/bad-status","http_status":403,"error":""},
                            {"url":"/post","http_status":200,"error":""},
                            {"url":"/transport-error","http_status":200,"error":"response_too_large"},
                            {"url":"/over","http_status":200,"error":""},
                            {"url":"/extra","http_status":200,"error":""}],
                "render_requests":[]}
        result=score(case,report,lambda url,origins:url,{},lambda key:("",key))
        self.assertEqual((result["missed"],result["overcrawled"]),(3,1))
        self.assertEqual(result["extra"],["/extra"])
        self.assertTrue(result["expected"]["/good"]["observed"])
        self.assertFalse(result["expected"]["/transport-error"]["observed"])

if __name__=="__main__":
    unittest.main()
