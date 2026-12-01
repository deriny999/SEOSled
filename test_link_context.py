import unittest

from crawler import PageParser, Reference


SITE = "https://example.test"


class LinkContextTests(unittest.TestCase):
    def parse(self, html):
        parser = PageParser()
        parser.feed(html)
        parser.close()
        return parser.observation(SITE + "/old/page?old=1")

    def test_duplicate_destinations_keep_distinct_mobile_and_content_context(self):
        observation = self.parse("""
            <html><body>
              <header>
                <nav id="desktop" class="menu wide"><a href="item">Каталог</a></nav>
                <nav id="mobile" class="menu mobile" aria-hidden="true">
                  <a href="item"><span>Услу</span><span>ги</span>
                     <img src="icon.svg" alt="и цены"></a>
                </nav>
              </header>
              <main><article id="guide" class="content">
                <a href="item">Совет <span>в статье</span></a>
                <a href="item" aria-label="Подробнее"><img src="arrow.svg" alt=""></a>
              </article></main>
              <base href="/catalog//">
            </body></html>
        """)
        links = observation.references
        self.assertEqual(len(links), 4)
        self.assertEqual([ref.raw for ref in links], ["item"] * 4)
        self.assertEqual([ref.target for ref in links], [SITE + "/catalog//item"] * 4)
        self.assertEqual([ref.task_kind for ref in links], ["page"] * 4)
        desktop, mobile, article, image_only = (ref.context for ref in links)
        self.assertEqual([ref["region"] for ref in (desktop, mobile, article, image_only)],
                         ["nav", "nav", "main", "main"])
        self.assertIn("nav#desktop.menu.wide", desktop["container"])
        self.assertIn("nav#mobile.menu.mobile", mobile["container"])
        self.assertIn("article#guide.content", article["container"])
        self.assertEqual(mobile["flags"], "aria-hidden")
        self.assertEqual([ref["anchor"] for ref in (desktop, mobile, article, image_only)],
                         ["Каталог", "Услуги и цены", "Совет в статье", "Подробнее"])
        self.assertEqual(image_only["aria_label"], "Подробнее")

    def test_template_foreign_and_inactive_occurrences_are_labeled_not_removed(self):
        observation = self.parse("""
            <body><a href="outer">До<template><nav hidden inert aria-hidden="true">
              <a href="draft"><span>В шаблоне</span></a>
            </nav></template>После</a>
            <svg><a href="symbol" aria-label="Значок"><path /></a></svg>
            <noscript><a href="nojs">Без скрипта</a></noscript>
            <a href="own" hidden>Скрытая</a></body>
        """)
        outer, draft, symbol, nojs, own = observation.references
        self.assertEqual([ref.raw for ref in observation.references],
                         ["outer", "draft", "symbol", "nojs", "own"])
        self.assertEqual(outer.context["anchor"], "ДоПосле")
        self.assertNotIn("flags", outer.context)
        self.assertEqual(draft.context["flags"], "template,hidden,inert,aria-hidden")
        self.assertEqual(draft.context["anchor"], "В шаблоне")
        self.assertEqual(symbol.context["flags"], "foreign")
        self.assertEqual(symbol.context["anchor"], "Значок")
        self.assertEqual(nojs.context["flags"], "noscript")
        self.assertEqual(own.context["flags"], "hidden")
        self.assertTrue(all(ref.task_kind == "page" for ref in observation.references))

    def test_void_elements_and_omitted_end_tags_do_not_leak_context(self):
        observation = self.parse("""
            <nav class="menu"><img src="x"><ul>
              <li><a href="one">One<br>first
              <li><a href="two"><span>Two</span>
            </ul></nav><main><div/><a href="three">Three<script>hidden()</script></a></main>
            <footer><a href="four"><img alt="Картинка" src="x"></a></footer>
            <a href="five">Body</a>
        """)
        one, two, three, four, five = (ref.context for ref in observation.references)
        self.assertEqual([c["region"] for c in (one, two, three, four, five)],
                         ["nav", "nav", "main", "footer", "body"])
        self.assertEqual([c["anchor"] for c in (one, two, three, four, five)],
                         ["One first", "Two", "Three", "Картинка", "Body"])
        self.assertNotIn("img", one["container"])
        self.assertNotIn("li > a", two["container"])
        self.assertNotIn("nav", three["container"])
        self.assertNotIn("div", three["container"])
        self.assertNotIn("footer", five["container"])

    def test_uri_resolution_and_body_canonical_evidence(self):
        observation = self.parse("""
            <a href="?">Empty query</a><a href="#fragment">Fragment</a>
            <a href="/a?x=1&amp;y=2"><span>Query &amp; text</span></a>
            <a href>Missing value</a><a>Missing href</a>
            <link rel="alternate canonical" href="../canonical">
            <base href="/one//two/"><base href="/ignored/">
        """)
        refs = observation.references
        self.assertEqual([ref.relation for ref in refs], ["link", "link", "link", "link", "canonical_ignored"])
        self.assertEqual([ref.raw for ref in refs], ["?", "#fragment", "/a?x=1&y=2", "", "../canonical"])
        self.assertEqual([ref.target for ref in refs], [
            SITE + "/one//two/?", SITE + "/one//two/", SITE + "/a?x=1&y=2",
            SITE + "/one//two/", SITE + "/one//canonical",
        ])
        self.assertEqual(refs[2].context["anchor"], "Query & text")
        self.assertEqual(refs[4].context["placement"], "body")
        self.assertEqual(observation.data["canonical"], [])
        self.assertEqual(observation.data["canonical_evidence"][0]["target"], SITE + "/one//canonical")
        self.assertFalse(observation.data["canonical_evidence"][0]["applicable"])
        self.assertIsNone(Reference("redirect", "/x", SITE + "/x", "page").context)


if __name__ == "__main__":
    unittest.main()
