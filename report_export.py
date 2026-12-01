"""CSV tables for a saved crawl and its observed link findings."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from typing import TextIO

from audit import _link_findings
from compare import _coverage, _report_parts
from site_audit import audit_site


COLUMNS = {
    "pages": ("url", "state", "http_status", "indexability", "reasons", "depth", "inlinks",
              "unique_inlink_sources", "outlinks", "external_outlinks", "internal_rel_counts",
              "internal_link_rank", "listed_in_sitemap",
              "title", "descriptions", "h1", "h2"),
    "links": ("source", "source_kind", "relation", "target", "raw", "in_scope",
              "region", "container", "anchor", "html_line", "html_column", "rel", "target_attribute"),
    "sitemap": ("url", "http_status", "indexability", "reasons", "in_scope", "sitemaps", "occurrences"),
    "link-issues": ("source", "target", "http_status", "href", "anchor", "region", "container", "line",
                    "column", "source_pages_count", "redirect_outcome", "final_url", "final_http_status", "issue_type", "reason"),
    "resources": ("url", "roles", "state", "http_status", "reason", "content_type", "content_length",
                  "wire_body_bytes", "decoded_bytes", "width", "height", "image_format",
                  "occurrences_count", "source_pages_count", "redirect_target"),
}


def _rows(report: dict, table: str, *, audit: dict | None = None, parts=None) -> Iterable[dict]:
    pages, edges = parts if parts is not None else _report_parts(report, "report")
    if table == "resources":
        from resource_audit import audit_resources

        analysis = audit_resources(report) if audit is None else audit.get("resources")
        if analysis is None:
            raise ValueError("resource analysis not run")
        for item in analysis["resources"]:
            metadata = item["metadata"] or {}
            dimensions = metadata.get("dimensions") or {}
            yield {
                **item, **metadata,
                "width": dimensions.get("width"), "height": dimensions.get("height"),
                "image_format": dimensions.get("format"),
                "source_pages_count": len({occurrence["source"] for occurrence in item["occurrences"]
                                           if occurrence["source_kind"] == "page"}),
            }
    elif table == "links":
        for edge in edges:
            context = edge.get("context")
            details = ("region", "container", "anchor", "html_line", "html_column", "rel", "target_attribute")
            yield {**edge, **{key: context.get(key) for key in details if isinstance(context, dict)}}
    elif table == "link-issues":
        for groups in (audit["links"] if audit is not None else _link_findings(pages, edges)).values():
            for group in groups:
                for source in group["occurrences"]:
                    location = source["html_locator"] or {}
                    redirect = group.get("redirect", {})
                    yield {
                        **source, **location, "target": group["target"], "http_status": group["http_status"],
                        "region": group["location"]["region"], "container": group["location"]["container"],
                        "source_pages_count": group["source_pages_count"], "redirect_outcome": redirect.get("outcome"),
                        "issue_type": group.get("issue_type"), "reason": group.get("reason"),
                        "final_url": redirect.get("final_url"), "final_http_status": redirect.get("final_http_status"),
                    }
    else:
        site = audit["site"] if audit is not None else audit_site(report, pages, edges, _coverage(report, pages))
        if table == "sitemap":
            for entry in site["sitemaps"]["entries"]:
                yield {**entry, "indexability": entry["indexability"]["status"],
                       "reasons": entry["indexability"]["reasons"]}
        else:
            for row in site["pages"]:
                observation = pages[row["url"]].get("observation")
                data = observation if isinstance(observation, dict) else {}
                content = data.get("content") if isinstance(data.get("content"), dict) else {}
                yield {
                    **row, "indexability": row["indexability"]["status"], "reasons": row["indexability"]["reasons"],
                    "title": data.get("title"), "descriptions": data.get("descriptions"),
                    "h1": data.get("h1"), "h2": content.get("h2"),
                }


def _cell(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value,str):
        from url_resolution import visible_controls
        value=visible_controls(value)
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n")) or value.lstrip(" \t\r\n\ufeff").startswith(("=", "+", "-", "@"))
    ):
        return "'" + value
    return value


def write_table(stream: TextIO, report: dict, table: str, *, audit: dict | None = None, parts=None) -> int:
    """Write UTF-8-ready CSV and neutralise spreadsheet formulas from fetched content."""
    if table not in COLUMNS:
        raise ValueError(f"unknown export table: {table}")
    columns = COLUMNS[table]
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(columns)
    count = 0
    for row in _rows(report, table, audit=audit, parts=parts):
        writer.writerow(_cell(row.get(column)) for column in columns)
        count += 1
    return count
