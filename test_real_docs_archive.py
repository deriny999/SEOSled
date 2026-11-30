"""Offline archive acceptance contracts, independent of optional Scrapy."""
import tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from experiments.real_docs_archive_review import read_archive,safe_name,resolution,depth
from crawler import Claim,Response,inspect_response,MAX_DOCUMENT_BYTES

class ArchiveReviewTests(unittest.TestCase):
    def test_archive_path_and_scope(self):
        prefix="python-3.14-docs-html/"
        self.assertEqual(safe_name(prefix+"library/index.html",prefix),"library/index.html")
        self.assertIsNone(safe_name("other/index.html",prefix))
        self.assertIsNone(safe_name(prefix+"source.js",prefix))
        for suffix in ("../index.html","/index.html","a/../b.html","a/./b.html","a\\b.html","a//b.html"):
            with self.assertRaises(ValueError):safe_name(prefix+suffix,prefix)
    def test_bounded_html_member_read(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"archive.zip"
            with zipfile.ZipFile(p,"w") as z:
                z.writestr("python-3.14-docs-html/index.html","<title>Index</title>")
                z.writestr("python-3.14-docs-html/library/test.html","<h1>Example</h1>")
                z.writestr("python-3.14-docs-html/script.js","ignored")
            self.assertEqual(set(read_archive(p,"python")),{"index.html","library/test.html"})
            with patch("experiments.real_docs_archive_review.MAX_PAGES",1):
                with self.assertRaisesRegex(ValueError,"member limit"):read_archive(p,"python")
    def test_archive_size_limit_is_not_html_observation(self):
        result=inspect_response(Claim(1,"page","https://archive.test/index.html",1,"fixture"),
          Response(200,b"<html>"+b"x"*MAX_DOCUMENT_BYTES,{"content-type":"text/html; charset=utf-8"}))
        self.assertEqual((result.state,result.reason),("failed","document_size_limit"))
    def test_depth_and_link_resolution(self):
        root="https://archive.test/index.html";child="https://archive.test/library/index.html"
        self.assertEqual(resolution(root,"library/index.html#section"),child)
        self.assertIsNone(resolution(root,"mailto:test@example.test"))
        self.assertEqual(depth(root,[(root,child),(child,root)]),{root:0,child:1})
