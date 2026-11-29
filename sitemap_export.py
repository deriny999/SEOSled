"""Generate a local XML sitemap from technically eligible saved URLs."""

from __future__ import annotations

from xml.etree import ElementTree

import httpx

from compare import _coverage, _report_parts
from crawler import origin
from site_audit import _indexability
from url_resolution import normalize_retrieval_url


def build_sitemap(report: dict) -> tuple[str, int, str]:
    pages, _ = _report_parts(report, "report")
    profile = report.get("profile")
    seed = profile.get("seed") if isinstance(profile, dict) else None
    scope = origin(seed) if isinstance(seed, str) else None
    if scope is None:
        raise ValueError("sitemap generation requires a valid crawl seed")
    urls = {
        str(httpx.URL(normalize_retrieval_url(url))) for url, task in pages.items()
        if origin(url) == scope and _indexability(url, task)["status"] == "eligible"
    }
    if not urls:
        raise ValueError("no technically eligible HTML URLs in the saved crawl")
    if len(urls) > 50_000:
        raise ValueError("sitemap exceeds 50,000 URLs")
    root = ElementTree.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for url in sorted(urls):
        if len(url) >= 2048:
            raise ValueError("sitemap URL must have fewer than 2048 characters")
        item = ElementTree.SubElement(root, "url")
        ElementTree.SubElement(item, "loc").text = url
    ElementTree.indent(root, space="  ")
    payload = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    if len(payload) > 52_428_800:
        raise ValueError("sitemap exceeds 50 MiB")
    coverage = _coverage(report, pages)
    status = coverage["status"]
    if coverage.get("scope_mode") == "list":
        status = status + "_url_list"
    return payload.decode("utf-8"), len(urls), status
