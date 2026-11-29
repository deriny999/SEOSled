from __future__ import annotations

import csv
import unittest
from io import StringIO

from compare import _coverage, _report_parts, compare_reports
from crawler import sitemap_references
from report_export import write_table
from site_audit import audit_site
from sitemap_export import build_sitemap


ROOT = "https://site.example/"
MAP = ROOT + "sitemap.xml"


def page(path="", *, state="done", status=200, reason="html", noindex=False, canonical=None):
    return {
        "url": ROOT + path, "kind": "page", "state": state, "http_status": status, "reason": reason,
        "observation": {"title": "A page", "noindex": noindex, "canonical": canonical or []},
    }


def edge(source, target, *, relation="link", source_kind="page", context=None):
    return {"source": source, "target": target, "raw": target, "relation": relation,
            "source_kind": source_kind, "in_scope": target.startswith(ROOT), "context": context}


def snapshot(tasks, edges, *, complete=True):
    return {
        "profile": {"seed": ROOT, "entry_urls": [ROOT + "orphan"]},
        "tasks": [*tasks, {"url": MAP, "kind": "sitemap", "state": "done", "reason": "urlset", "http_status": 200}],
        "links": edges, "complete": complete, "ready_for_analysis": complete,
        "coverage": {"limited": not complete}, "sitemap_gaps": [],
    }


def analyse(report):
    pages, links = _report_parts(report, "report")
    return audit_site(report, pages, links, _coverage(report, pages))


class SiteAuditTests(unittest.TestCase):
    def test_depth_and_sitemap_candidates_keep_discovery_sources_separate(self):
        report = snapshot(
            [page(), page("old", status=301, reason="redirect"), page("destination"), page("orphan")],
            [
                edge(ROOT, ROOT + "old", context={"rel": "nofollow ugc"}),
                edge(ROOT + "old", ROOT + "destination", relation="redirect"),
                edge(ROOT + "orphan", ROOT + "orphan"),
                edge(ROOT, "https://outside.example/"),
                edge(MAP, ROOT + "orphan", relation="sitemap_entry", source_kind="sitemap"),
            ],
        )
        result = analyse(report)
        rows = {item["url"]: item for item in result["pages"]}
        self.assertEqual(result["graph_status"], "complete_within_static_scope")
        self.assertEqual(rows[ROOT]["depth"], 0)
        self.assertEqual(rows[ROOT + "destination"]["depth"], 2)
        self.assertIsNone(rows[ROOT + "orphan"]["depth"])
        self.assertEqual(rows[ROOT + "orphan"]["other_inlink_sources"], 0)
        self.assertEqual(rows[ROOT]["internal_rel_counts"], {"nofollow": 1, "ugc": 1, "sponsored": 0, "unknown": 0})
        self.assertEqual(result["sitemaps"]["unreachable_listed_candidates"], [ROOT + "orphan"])
        self.assertEqual(result["external_targets"][0]["occurrences"], 1)

    def test_rank_and_outlink_counts_use_unique_observed_targets(self):
        report = snapshot([page(), page("a"), page("b")], [
            edge(ROOT, ROOT + "a"), edge(ROOT, ROOT + "a"), edge(ROOT + "b", ROOT + "a"),
        ])
        rows = {item["url"]: item for item in analyse(report)["pages"]}
        self.assertEqual(rows[ROOT + "a"]["inlinks"], 3)
        self.assertEqual(rows[ROOT + "a"]["unique_inlink_sources"], 2)
        self.assertEqual(rows[ROOT]["unique_outlinks"], 1)
        self.assertGreater(rows[ROOT + "a"]["internal_link_rank"], rows[ROOT]["internal_link_rank"])
        self.assertAlmostEqual(sum(item["internal_link_rank"] for item in rows.values()), 100, places=4)

    def test_sitemap_keeps_blocked_unobserved_and_ineligible_distinct(self):
        tasks = [page(), page("blocked", state="skipped", status=None, reason="robots"),
                 page("queued", state="pending", status=None, reason=None), page("noindex", noindex=True),
                 page("alias", canonical=[ROOT + "canonical"]), page("pdf", reason="http_response")]
        targets = ["blocked", "queued", "noindex", "alias", "pdf"]
        result = analyse(snapshot(tasks, [
            edge(MAP, ROOT + path, relation="sitemap_entry", source_kind="sitemap") for path in targets
        ], complete=False))
        indexability = {entry["url"]: entry["indexability"] for entry in result["sitemaps"]["entries"]}
        self.assertEqual(result["graph_status"], "partial")
        self.assertEqual(indexability[ROOT + "blocked"]["status"], "blocked")
        self.assertEqual(indexability[ROOT + "queued"]["status"], "unknown")
        self.assertEqual(indexability[ROOT + "noindex"]["reasons"], ["noindex"])
        self.assertEqual(indexability[ROOT + "alias"]["reasons"], ["canonical_elsewhere"])
        self.assertEqual(indexability[ROOT + "pdf"]["reasons"], ["unanalysed_content"])

    def test_sitemap_alternates_are_recorded_without_enqueuing_them(self):
        kind, links = sitemap_references(b"""
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
              <url><loc>https://site.example/</loc>
                <xhtml:link rel="alternate" hreflang="en" href="https://site.example/en"/>
                <xhtml:link rel="alternate" hreflang="fr"/>
              </url>
            </urlset>""", MAP)
        self.assertEqual(kind, "urlset")
        self.assertEqual([(ref.relation, ref.task_kind) for ref in links],
                         [("sitemap_entry", "page"), ("sitemap_alternate", None), ("sitemap_alternate", None)])
        self.assertEqual(links[1].context, {"page": ROOT, "lang": "en"})
        self.assertEqual(links[2].target, "")

    def test_export_uses_unambiguous_headers_and_sanitises_cells(self):
        report = snapshot([page(), page("missing", status=404, reason="http_response")], [
            edge(ROOT, ROOT + "missing", context={"region": "main", "container": "main", "anchor": " =1+1",
                                                "html_line": "2", "html_column": "5"}),
        ])
        stream = StringIO()
        self.assertEqual(write_table(stream, report, "link-issues"), 1)
        first = next(csv.DictReader(StringIO(stream.getvalue())))
        self.assertEqual(first["anchor"], "' =1+1")
        self.assertEqual(first["http_status"], "404")
        self.assertEqual(first["line"], "2")

    def test_generated_sitemap_contains_only_eligible_and_encoded_urls(self):
        report = snapshot([page(), page("страница?a=1&b=2"), page("hidden", noindex=True),
                           page("alias", canonical=[ROOT])], [])
        xml, count, coverage = build_sitemap(report)
        self.assertEqual(count, 2)
        self.assertEqual(coverage, "complete_within_crawl")
        self.assertIn("%D1%81%D1%82", xml)
        self.assertIn("?a=1&amp;b=2", xml)
        _, links = sitemap_references(xml.encode(), MAP)
        self.assertEqual(links[0].target, ROOT)
        self.assertEqual(len(links), 2)

    def test_comparison_handles_new_text_and_unknown_legacy_observations(self):
        def observed(heading, words, scripts):
            task = page()
            task["observation"].update(
                content={"version": 1, "h2": {"count": 1, "values": [{"value": heading, "truncated": False}],
                                             "values_truncated": False},
                         "text": {"normalization": "nfkc_casefold_whitespace_v1", "word_count": words,
                                  "fingerprint_sha256": heading}},
                markup={"version": 1, "json_ld": {"scripts": scripts, "types": ["Article"] if scripts else []}},
            )
            return snapshot([task], [])
        before = observed("Previous", 3, [])
        after = observed("Edited", 4, [{"valid_json": True, "issues": []}])
        changes = compare_reports(before, after)["pages"]["changes"][0]["fields"]
        self.assertEqual(changes["h2"], {"before": ["Previous"], "after": ["Edited"]})
        self.assertEqual(changes["content_word_count"], {"before": 3, "after": 4})
        self.assertEqual(changes["json_ld_types"], {"before": [], "after": ["Article"]})
        legacy = compare_reports(snapshot([page()], []), after)["pages"]
        self.assertEqual(legacy["changes"], [])
        self.assertEqual(legacy["unavailable"][0]["fields"]["h2"], {"before": "unobserved", "after": "observed"})
