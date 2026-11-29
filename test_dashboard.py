import re
import socket
import unittest
from html.parser import HTMLParser
from unittest.mock import patch

from dashboard import build_dashboard


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.attrs = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.extend(attrs)


def legacy_data():
    report = {
        "crawler_version": "0.1.2",
        "profile": {"seed": "https://fixture.test/"},
        "tasks": [
            {"kind": "page", "url": "https://fixture.test/", "state": "done", "http_status": 200, "reason": "html"},
            {"kind": "page", "url": "https://fixture.test/missing", "state": "done", "http_status": 404, "reason": "http_response"},
            {"kind": "page", "url": "https://fixture.test/pending", "state": "pending", "http_status": 404, "reason": "retryable_http_response"},
            {"kind": "sitemap", "url": "https://fixture.test/sitemap.xml", "state": "done", "http_status": 200},
        ],
        "links": [],
    }
    audit = {
        "coverage": {"status": "limited", "limit_reasons": ["request_budget"]},
        "links": {"broken_404": [{
            "target": "https://fixture.test/missing", "http_status": 404,
            "location": {"region": "nav", "container": "body > nav"},
            "occurrences_count": 1,
            "occurrences": [{"source": "https://fixture.test/"}],
        }], "redirects": []},
    }
    return report, audit


class DashboardTests(unittest.TestCase):
    def test_legacy_report_is_offline_and_missing_features_are_not_zero(self):
        report, audit = legacy_data()
        with patch.object(socket, "socket", side_effect=AssertionError("network attempted")):
            html = build_dashboard(report, audit)
        self.assertIn("Обход ограничен", html)
        self.assertIn("достигнут лимит запросов", html)
        self.assertIn("URL страниц в отчёте</dt><dd>3</dd>", html)
        self.assertIn("Завершённые ответы</dt><dd>2</dd>", html)
        self.assertIn("Разобранные HTML</dt><dd>1</dd>", html)
        self.assertIn("Без завершённого ответа</dt><dd>1</dd>", html)
        self.assertIn("Данные о содержимом отсутствуют", html)
        self.assertIn("Страниц с данными</dt><dd>—</dd>", html)
        self.assertIn("Данные по разделам недоступны", html)
        self.assertIn("https://fixture.test/missing", html)
        self.assertIn("Групп со статусом 404</dt><dd>1</dd>", html)
        self.assertIn("Групп с перенаправлением</dt><dd>0</dd>", html)

    def test_extended_audit_counts_and_unknown_sitemaps(self):
        report, audit = legacy_data()
        audit["site"] = {
            "pages": [{"indexability": {"status": "eligible"}},
                      {"indexability": {"status": "blocked"}},
                      {"indexability": {"status": "unknown"}}],
            "sections": [{"path_prefix": "/catalog", "url_count": 3,
                          "indexability": {"eligible": 1, "unknown": 1}}],
            "sitemaps": {"urlsets": ["one"], "entries": [{}, {}],
                         "unreachable_listed_candidates": None,
                         "eligible_pages_outside_observed_sitemaps": []},
        }
        audit["content"] = {"pages": [{}, {}], "unknown": [{}], "exact_duplicates": [{}],
                            "similarity_candidates": [{}, {}], "similarity_coverage": {"partial": True}}
        audit["markup"] = {"coverage": {"json_ld_unavailable": ["/old"], "hreflang_unavailable": ["/old"]},
                           "json_ld": {"pages": [{"invalid_json_count": 2}, {"invalid_json_count": 0}]},
                           "hreflang": {"pages": [{"html_markup_available": True, "annotations": [{}]}]}}
        html = build_dashboard(report, audit)
        for expected in (
            "Допускается по признакам</dt><dd>1</dd>",
            "Заблокировано robots.txt</dt><dd>1</dd>",
            "Недостаточно данных</dt><dd>1</dd>",
            "Прочитано карт URL</dt><dd>1</dd>",
            "Адресов в картах</dt><dd>2</dd>",
            "Кандидаты без пути по ссылкам</dt><dd>—</dd>",
            "Допустимые вне прочитанных карт</dt><dd>0</dd>",
            "Точные дубли: групп</dt><dd>1</dd>",
            "Похожие тексты: пар</dt><dd>2</dd>",
            "охватывает не все подходящие страницы",
            "Страниц с ошибкой JSON</dt><dd>1</dd>",
            "URL с hreflang</dt><dd>1</dd>",
            "/catalog",
        ):
            self.assertIn(expected, html)

    def test_unavailable_markup_does_not_claim_zero_errors(self):
        report, audit = legacy_data()
        audit["content"] = {"pages": [], "unknown": [{"url": "/old"}], "exact_duplicates": [],
                            "similarity_candidates": []}
        audit["markup"] = {"coverage": {"json_ld_unavailable": ["/old"], "hreflang_unavailable": ["/old"]},
                           "json_ld": {"pages": []}, "hreflang": {"pages": [
                               {"html_markup_available": False, "annotations": []}]}}
        html = build_dashboard(report, audit)
        self.assertIn("Точные дубли: групп</dt><dd>—</dd>", html)
        self.assertIn("Страниц с ошибкой JSON</dt><dd>—</dd>", html)
        self.assertIn("URL с hreflang</dt><dd>—</dd>", html)
        self.assertIn("JSON-LD недоступен</dt><dd>1</dd>", html)

    def test_all_external_text_is_escaped_and_no_active_content_is_generated(self):
        report, audit = legacy_data()
        payload = '</td><script>alert("x")</script><img src=x onerror=alert(1)>'
        report["profile"]["seed"] = payload
        report["crawler_version"] = payload
        audit["coverage"]["limit_reasons"] = [payload]
        group = audit["links"]["broken_404"][0]
        group["target"] = payload
        group["occurrences"][0]["source"] = payload
        group["location"]["container"] = payload
        audit["site"] = {"sections": [{"path_prefix": payload, "url_count": 1, "indexability": {}}]}
        html = build_dashboard(report, audit)
        self.assertNotIn(payload, html)
        self.assertIn("&lt;script&gt;", html)
        parser = Tags()
        parser.feed(html)
        self.assertTrue({"script", "img", "a", "iframe", "link", "form", "object"}.isdisjoint(parser.tags))
        self.assertFalse(any(name.startswith("on") for name, _ in parser.attrs))
        self.assertNotRegex(html, r"(?i)url\s*\(")
        self.assertIn("default-src 'none'", html)

    def test_missing_or_malformed_nested_fields_remain_unknown(self):
        html = build_dashboard({"tasks": []}, {"coverage": {"status": []},
             "site": {"pages": [{"indexability": {"status": []}}],
                      "sections": [{"path_prefix": "/x", "url_count": 1}]},
             "links": {"redirects": [{"redirect": {"outcome": []}}]}})
        self.assertIn("Полнота не установлена", html)
        self.assertIn("Недостаточно данных</dt><dd>1</dd>", html)
        self.assertIn("Данные о ссылках недоступны", html)
        self.assertIn("Нет данных", html)
        self.assertIn('<span class="cell-label">Допускается</span><span>—</span>', html)

    def test_large_link_groups_show_explicit_display_limit(self):
        report, audit = legacy_data()
        audit["links"]["broken_404"] = [audit["links"]["broken_404"][0]] * 51
        html = build_dashboard(report, audit)
        self.assertIn("Групп со статусом 404</dt><dd>51</dd>", html)
        self.assertIn("Показано 50 из 51 групп", html)
        self.assertEqual(len(re.findall(r'<span>https://fixture\.test/missing</span>', html)), 50)


if __name__ == "__main__":
    unittest.main()
