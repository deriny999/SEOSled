"""Bounded source text recovery for repeated document roots."""
import unittest
from content_audit import inspect_content
SEED="https://fixture.test/"

class ContentScopeTests(unittest.TestCase):
    def text(self,html,**kwargs):
        return inspect_content(html,SEED,**kwargs)["text"]
    def test_repeated_body_retains_main_scope(self):
        a=self.text("<html><body><main><p>One two</p><body><p>Three four</p></body><p>Five six</p></main><p>Outside</p></body></html>")
        b=self.text("<html><body><main><p>One two</p><p>Three four</p><p>Five six</p></main><p>Outside</p></body></html>")
        self.assertEqual(a,b);self.assertEqual(a["word_count"],6)
    def test_document_end_inside_article_does_not_discard_text(self):
        a=self.text("<html><body><article>First</body></html> second</article>")
        b=self.text("<html><body><article>First second</article></body></html>")
        self.assertEqual(a,b)
    def test_nonspace_head_data_closes_head(self):
        a=self.text("<html><head><title>Metadata</title>Direct words<body><p>Body content</p>")
        b=self.text("<html><head><title>Metadata</title></head><body>Direct words<p>Body content</p>")
        self.assertEqual(a,b);self.assertEqual(a["word_count"],4)
    def test_protected_head_text_is_not_exposed(self):
        a=self.text('<head><title>Metadata only</title><script>const x="hidden";</script><style>p { color:red }</style><template><body>Invisible words</body></template><noscript>Fallback words</noscript><body><main>Actual body</main>')
        self.assertEqual(a["source"],"main");self.assertEqual(a["word_count"],2)
    def test_xhtml_recovery_not_applied(self):
        a=self.text("<head>Head text<body>Body text</body></head>",html_syntax=False)
        self.assertEqual(a["word_count"],0)
    def test_nested_article_does_not_duplicate_words(self):
        a=self.text("<article>One<article>Two</article> Three</article>")
        self.assertEqual(a["source"],"article");self.assertEqual(a["word_count"],3)
