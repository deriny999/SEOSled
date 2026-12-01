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

    def test_stray_br_end_token_is_a_body_text_break(self):
        a=self.text("<main><p>First.</br><a>Second</a></p></main>")
        b=self.text("<main><p>First.<br><a>Second</a></p></main>")
        self.assertEqual(a,b)
        self.assertEqual(a["word_count"],2)
        self.assertNotEqual(a,self.text("<main><p>First.<a>Second</a></p></main>"))

    def test_stray_br_does_not_change_xml_or_protected_markup(self):
        a=self.text("<main>One</br>Two</main>",html_syntax=False)
        b=self.text("<main>OneTwo</main>",html_syntax=False)
        self.assertEqual(a,b)
        for tag in ("template","noscript","svg","math","iframe","select","table"):
            with self.subTest(tag=tag):
                self.assertEqual(self.text(f"<main>One<{tag}></br></{tag}>Two</main>"),
                                 self.text(f"<main>One<{tag}></{tag}>Two</main>"))
        self.assertEqual(self.text("<main>One<span hidden>Hidden</br>text</span>Two</main>"),
                         self.text("<main>One<span hidden>Hiddentext</span>Two</main>"))

    def test_nested_anchor_ends_direct_hidden_anchor(self):
        a=self.text('<main>Before <a aria-hidden="true">Hidden<a>Visible</a> after</a></main>')
        b=self.text('<main>Before <a aria-hidden="true">Hidden</a><a>Visible</a> after</main>')
        self.assertEqual(a,b)

    def test_nested_anchor_reparents_single_div(self):
        a=self.text('<main>Before <a aria-hidden="true"><div>Hidden<a>Visible words</a></div></a> after</main>')
        b=self.text('<main>Before <a aria-hidden="true"></a><div><a aria-hidden="true">Hidden</a><a>Visible words</a></div> after</main>')
        self.assertEqual(a,b)

    def test_nested_anchor_preserves_independent_hidden_scope(self):
        for attr in ("hidden", "inert", 'aria-hidden="true"', 'style="display:none"'):
            with self.subTest(attr=attr):
                for markup in (
                    f'<main>One <a aria-hidden="true"><div {attr}>Hidden<a>More hidden</a></div></a> Two</main>',
                    f'<main>One <div {attr}><a aria-hidden="true"><div>Hidden<a>More hidden</a></div></a></div> Two</main>',
                ):
                    self.assertEqual(self.text(markup),self.text("<main>One Two</main>"))

    def test_nested_anchor_does_not_repair_protected_or_xml(self):
        for tag in ("template","noscript","svg","math","iframe"):
            with self.subTest(tag=tag):
                self.assertEqual(self.text(f'<main>One<{tag}><a aria-hidden="true"><div><a>Hidden</a></div></a></{tag}>Two</main>'),
                                 self.text(f"<main>One<{tag}></{tag}>Two</main>"))
        self.assertEqual(self.text('<main>One <a aria-hidden="true"><div><a>Hidden</a></div></a> Two</main>',html_syntax=False),
                         self.text("<main>One Two</main>",html_syntax=False))

    def test_stray_li_end_does_not_pop_outer_hidden_list_item(self):
        for tag in ("ul","ol"):
            with self.subTest(tag=tag):
                a=self.text(f'<body><ul><li><div hidden><{tag}></li><li>Hidden text</li></{tag}></div></li></ul><p>Visible text</p></body>')
                b=self.text(f'<body><ul><li><div hidden><{tag}><li>Hidden text</li></{tag}></div></li></ul><p>Visible text</p></body>')
                self.assertEqual(a,b)
                self.assertEqual(a["word_count"],2)

    def test_li_end_still_closes_in_scope(self):
        a=self.text('<body><ul><li hidden>Hidden</li><li>Visible</li></ul></body>')
        self.assertEqual(a,self.text("<body>Visible</body>"))
