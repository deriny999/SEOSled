import json
import unittest
from unittest.mock import patch

from content_audit import (
    MAX_IMAGES, MAX_SIMILARITY_PAGES, MAX_VALUE_LENGTH, audit_content, inspect_content,
)


SITE = "https://example.test"


def task(content=None, *, state="done", reason="html", status=200):
    observation = {} if content is None else {"content": content}
    return {"state": state, "reason": reason, "http_status": status, "observation": observation}


def document(body):
    return "<!doctype html><html><head><title>Title</title></head><body>" + body + "</body></html>"


class ContentObservationTests(unittest.TestCase):
    def test_h2_keywords_social_images_and_base_are_observed_without_fetching(self):
        html = '''<!doctype html><html><head>
<meta name="keywords" content="pipes, steel"><meta name="KEYWORDS" content="">
<meta property="og:title" content="  A title  "><meta property="og:image" content="card.jpg?token=secret">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="data:image/png;base64,secret">
</head><body><img src="before.jpg?key=secret" alt="Pipe" width="300" height="200">
<base href="/assets//photos/"><base href="/ignored/">
<main><h2>One <em>and</em> <img alt="icon"> two<br>lines</h2><h2>Next</h2>
<img src="https://name:password@example.test/private.png?secret=value" alt="">
<img src="missing.png"><img src="blank.png" alt=" " width="0" height="80px">
<img srcset="one.jpg 1x" role="presentation" hidden></main></body></html>'''
        with patch("socket.create_connection", side_effect=AssertionError("network requested")):
            result = inspect_content(html, SITE + "/catalog/page")
        self.assertEqual(result["h2"]["count"], 2)
        self.assertEqual([item["value"] for item in result["h2"]["values"]], ["One and icon two lines", "Next"])
        self.assertEqual(result["meta_keywords"]["count"], 2)
        self.assertEqual([v["value"] for v in result["meta_keywords"]["values"]], ["pipes, steel", ""])
        self.assertEqual(result["social"]["og:title"]["values"][0]["value"], "A title")
        self.assertEqual(result["social"]["og:image"]["values"][0]["url"], SITE + "/assets//photos/card.jpg")
        self.assertEqual(result["social"]["twitter:image"]["values"][0]["type"], "data")
        images = result["images"]
        self.assertEqual(images["count"], 6)
        self.assertEqual(images["alt_missing"], 2)
        self.assertEqual(images["alt_empty"], 1)
        self.assertEqual(images["alt_whitespace"], 1)
        self.assertEqual(images["decorative_candidates"], 2)
        self.assertEqual(images["width_invalid"], 1)
        self.assertEqual(images["height_invalid"], 1)
        first = images["items"][0]
        self.assertEqual(first["src"]["url"], SITE + "/assets//photos/before.jpg")
        self.assertTrue(first["src"]["query_omitted"])
        self.assertEqual(first["width"], {"status": "declared", "value": 300})
        self.assertEqual(first["html_locator"]["line"], 5)
        self.assertEqual(images["items"][2]["src"]["url"], SITE + "/private.png")
        self.assertTrue(images["items"][-1]["srcset_present"])
        self.assertIn("hidden", images["items"][-1]["flags"])
        serialized = json.dumps(result)
        for secret in ("token=secret", "key=secret", "password", "secret=value", "base64,secret"):
            self.assertNotIn(secret, serialized)

    def test_first_empty_or_invalid_base_does_not_choose_a_later_base(self):
        for first in ('<base href="">', '<base href="https://[">'):
            with self.subTest(first=first):
                result = inspect_content(first + '<base href="/later/"><img src="one.jpg">', SITE + "/dir/page")
                self.assertEqual(result["images"]["items"][0]["src"]["url"], SITE + "/dir/one.jpg")

    def test_text_uses_visible_static_content_and_stable_normalization(self):
        first = document('''<header>Navigation heading</header><nav>Discard nav</nav>
<main><p>Привет <b>МИР</b>!</p><p>  Two&nbsp;words. </p><script>hidden script</script>
<p hidden>hidden attribute</p><p aria-hidden="true">hidden aria</p>
<div style="color:red; display: none !important;">hidden style</div>
<template>hidden template</template><noscript>hidden noscript</noscript>
<aside>hidden sidebar</aside></main><footer>Discard footer</footer>''')
        second = document("<main><p>привет мир!</p><p>two words.</p></main>")
        a, b = inspect_content(first, SITE + "/a"), inspect_content(second, SITE + "/b")
        self.assertEqual(a["text"]["source"], "main")
        self.assertEqual(a["text"]["word_count"], 4)
        self.assertEqual(a["text"]["fingerprint_sha256"], b["text"]["fingerprint_sha256"])
        self.assertNotIn("Привет", json.dumps(a, ensure_ascii=False))

    def test_main_article_then_body_fallback_and_empty_html(self):
        article = inspect_content(document("<main><p hidden>Nothing</p></main><article>Use article</article>"), SITE)
        body = inspect_content(document("<nav>Ignored</nav><div>Use body</div>"), SITE)
        empty = inspect_content(document("<nav>Ignored</nav><script>Only script</script>"), SITE)
        self.assertEqual((article["text"]["source"], article["text"]["word_count"]), ("article", 2))
        self.assertEqual((body["text"]["source"], body["text"]["word_count"]), ("body", 2))
        self.assertEqual((empty["text"]["source"], empty["text"]["word_count"]), ("none", 0))
        self.assertIsNone(empty["text"]["fingerprint_sha256"])

    def test_title_outside_an_explicit_head_is_not_body_text(self):
        content = inspect_content("<title>Metadata only</title><main>Real text</main>", SITE)
        self.assertEqual(content["text"]["word_count"], 2)
        self.assertEqual(content["text"]["source"], "main")

    def test_bounded_evidence_and_full_counts(self):
        html = ('<meta name="keywords" content="' + ('a' * 400) + '">') * 12
        html += "".join('<img src="/p.jpg" alt="x">' for _ in range(MAX_IMAGES + 9))
        html += "".join('<h2>' + ('h' * 400) + '</h2>' for _ in range(105))
        result = inspect_content(html, SITE)
        self.assertEqual(result["images"]["count"], MAX_IMAGES + 9)
        self.assertEqual(len(result["images"]["items"]), MAX_IMAGES)
        self.assertTrue(result["images"]["items_truncated"])
        self.assertEqual(result["h2"]["count"], 105)
        self.assertTrue(result["h2"]["values_truncated"])
        self.assertEqual(len(result["h2"]["values"][0]["value"]), MAX_VALUE_LENGTH)
        self.assertTrue(result["h2"]["values"][0]["truncated"])
        self.assertEqual(result["meta_keywords"]["count"], 12)
        self.assertTrue(result["meta_keywords"]["values_truncated"])

    def test_omitted_h2_end_tags_and_inactive_markup(self):
        html = '<h2>First<h2>Second</h2><template><h2>No</h2></template><h2>Third<script>bad</script>end</h2>'
        result = inspect_content(html, SITE)
        self.assertEqual([h["value"] for h in result["h2"]["values"]], ["First", "Second", "Thirdend"])


class ContentAuditTests(unittest.TestCase):
    def test_http_observation_is_usable_by_offline_content_audit(self):
        from crawler import Claim, Response, inspect_response

        url = SITE + "/product"
        response = Response(200, document('<main><h2>Pipe sizes</h2><img src="one.png"></main>').encode(),
                            {"content-type": "text/html; charset=utf-8"})
        with patch("socket.create_connection", side_effect=AssertionError("network requested")):
            observed = inspect_response(Claim(1, "page", url, 1, "lease"), response)
            saved = {url: {"state": observed.state, "reason": observed.reason, "http_status": 200,
                           "observation": observed.data}}
            result = audit_content(saved)
        self.assertEqual(result["unknown"], [])
        page = result["pages"][0]
        self.assertEqual(page["h2"]["values"][0]["value"], "Pipe sizes")
        self.assertEqual(page["images"]["alt_missing"], 1)
        self.assertEqual(page["images"]["items"][0]["src"]["url"], SITE + "/one.png")

    def test_exact_and_approximate_comparison_are_bounded_and_leave_short_text_out(self):
        words = [f"word{i}" for i in range(180)]
        original = " ".join(words)
        near = " ".join(words[:85] + ["changed"] + words[86:])
        unrelated = " ".join(f"different{i}" for i in range(180))
        pages = {
            SITE + "/a": task(inspect_content(document("<main>" + original + "</main>"), SITE)),
            SITE + "/b": task(inspect_content(document("<main>" + original.upper() + "</main>"), SITE)),
            SITE + "/c": task(inspect_content(document("<main>" + near + "</main>"), SITE)),
            SITE + "/d": task(inspect_content(document("<main>" + unrelated + "</main>"), SITE)),
            SITE + "/short1": task(inspect_content(document("<main>short text</main>"), SITE)),
            SITE + "/short2": task(inspect_content(document("<main>short text</main>"), SITE)),
        }
        result = audit_content(pages)
        self.assertEqual(len(result["exact_duplicates"]), 1)
        self.assertEqual(result["exact_duplicates"][0]["urls"], [SITE + "/a", SITE + "/b"])
        pairs = {tuple(row["urls"]) for row in result["similarity_candidates"]}
        self.assertEqual(pairs, {(SITE + "/a", SITE + "/c"), (SITE + "/b", SITE + "/c")})
        self.assertTrue(all(row["estimated_jaccard"] >= 0.8 for row in result["similarity_candidates"]))
        self.assertEqual(result["similarity_coverage"]["eligible_pages"], 4)
        self.assertFalse(result["similarity_coverage"]["partial"])
        self.assertNotIn("word0 word1", json.dumps(result))

    def test_legacy_partial_invalid_and_nonhtml_remain_unknown_or_excluded(self):
        content = inspect_content(document("<main>Some text</main>"), SITE)
        content.pop("images")
        content["text"]["similarity"] = {"status": "available", "signature": ["broken"]}
        pages = {
            SITE + "/legacy": task(),
            SITE + "/partial": task(content),
            SITE + "/invalid": task({"version": 100}),
            SITE + "/pending": task(state="pending"),
            SITE + "/not-html": task(reason="http_response"),
            SITE + "/unknown-status": task(status=None),
        }
        result = audit_content(pages)
        self.assertEqual(len(result["pages"]), 1)
        unknown = {row["url"]: row["fields"] for row in result["unknown"]}
        self.assertEqual(unknown[SITE + "/legacy"], ["content"])
        self.assertEqual(unknown[SITE + "/invalid"], ["content"])
        self.assertEqual(unknown[SITE + "/partial"], ["images", "text.similarity"])
        self.assertIsNone(result["pages"][0]["images"])
        self.assertEqual(result["pages"][0]["text"]["similarity_status"], "unknown")
        self.assertEqual(result["exact_duplicates"], [])

    def test_corrupt_saved_fields_are_unknown_and_unrecognized_data_is_not_copied(self):
        content = inspect_content(document('<main>Text<img src="/one.jpg" alt="ok"></main>'), SITE)
        content["h2"] = {"count": "bad", "values": [], "values_truncated": False}
        content["images"]["items"][0]["raw_body"] = "DO NOT COPY BODY"
        content["social"] = {"unrecognized": {"raw_body": "DO NOT COPY SOCIAL"}}
        result = audit_content({SITE + "/a": task(content)})
        self.assertEqual(result["unknown"][0]["fields"], ["h2", "social"])
        self.assertNotIn("DO NOT COPY", json.dumps(result))
        self.assertEqual(result["pages"][0]["images"]["items"][0]["alt"], "ok")

    def test_word_limit_keeps_exact_count_and_refuses_partial_similarity(self):
        text = " ".join(f"w{i}" for i in range(20_001))
        result = inspect_content(document("<main>" + text + "</main>"), SITE)
        self.assertEqual(result["text"]["word_count"], 20_001)
        self.assertEqual(result["text"]["similarity"]["status"], "word_limit_exceeded")
        self.assertEqual(result["text"]["similarity"]["signature"], [])

    def test_sampling_limit_is_deterministic_and_disclosed(self):
        text = " ".join(f"item{i}" for i in range(90))
        observation = inspect_content(document("<main>" + text + "</main>"), SITE)
        pages = {SITE + f"/{i}": task(observation) for i in range(MAX_SIMILARITY_PAGES + 2)}
        result = audit_content(pages)
        coverage = result["similarity_coverage"]
        self.assertEqual(coverage["eligible_pages"], MAX_SIMILARITY_PAGES + 2)
        self.assertEqual(coverage["compared_pages"], MAX_SIMILARITY_PAGES)
        self.assertTrue(coverage["partial"])
        self.assertEqual(result["similarity_candidates"], [])
        reversed_result = audit_content(dict(reversed(list(pages.items()))))
        self.assertEqual(result, reversed_result)


if __name__ == "__main__":
    unittest.main()
