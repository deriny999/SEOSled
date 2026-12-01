"""Content recovery for omitted HTML head termination and unsafe media."""
import unittest
from content_audit import inspect_content

SEED="https://fixture.test/"

class ContentRecoveryTests(unittest.TestCase):
    def test_missing_head_end_recovers_main_and_body(self):
        for content in ("<main><h1>Article title</h1><p>Body text</p></main>","<h1>Article title</h1><p>Body text</p>"):
            with self.subTest(content=content):
                a=inspect_content("<html><head><title>Excluded title</title><body>"+content+"</body></html>",SEED)
                b=inspect_content("<html><head><title>Excluded title</title></head><body>"+content+"</body></html>",SEED)
                self.assertEqual(a["text"],b["text"])
                self.assertEqual(a["text"]["word_count"],4)
    def test_head_template_noscript_raw_markup_does_not_leak(self):
        a=inspect_content('<html><head><title>Meta</title><template><main>Hidden template</main></template><noscript><div>Inactive</div></noscript><script>const x="<body>";</script><body><main>Actual body</main></body></html>',SEED)
        self.assertEqual(a["text"]["source"],"main")
        self.assertEqual(a["text"]["word_count"],2)
    def test_implicit_head_end_without_explicit_body(self):
        a=inspect_content("<head><title>Meta</title><article>Real article</article>",SEED)
        self.assertEqual(a["text"]["source"],"article")
        self.assertEqual(a["text"]["word_count"],2)
    def test_xhtml_does_not_use_html_recovery(self):
        a=inspect_content("<head><title>Meta</title><body>Malformed XML</body></head>",SEED,html_syntax=False)
        self.assertEqual(a["text"]["word_count"],0)
    def test_unsafe_media_and_base_evidence_not_rewritten(self):
        a=inspect_content('<head><base href="https://fixture.test/bad&#10;base/"><meta property="og:image" content="https://fixture.test/a&#8;b"></head><body><img src="safe.png"><img src="https://fixture.test/a&#9;b"><img src="&#8;"></body>',SEED)
        images=a["images"]["items"]
        self.assertEqual(images[0]["src"]["url"],SEED+"safe.png")
        self.assertEqual(images[1]["src"]["type"],"invalid")
        self.assertIsNone(images[1]["src"]["url"])
        self.assertEqual(images[2]["src"]["type"],"invalid")
        self.assertEqual(a["social"]["og:image"]["values"][0]["type"],"invalid")
