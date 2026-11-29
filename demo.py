"""Run a reproducible SEO crawl against a small in-process website fixture."""

from __future__ import annotations

import argparse
import gzip
import json
import tempfile
from pathlib import Path

from crawler import Claim, Crawl, Profile, Response


SITE = "https://fixture.test"
PROFILE = Profile(seed=SITE + "/")


def html(text: str) -> Response:
    return Response(200, text.encode(), {"Content-Type": "text/html; charset=utf-8"})


def sitemap(kind: str, destinations: list[str]) -> bytes:
    entry = "sitemap" if kind == "sitemapindex" else "url"
    rows = "".join(f"<{entry}><loc>{SITE}{path}</loc></{entry}>" for path in destinations)
    return f'<{kind} xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</{kind}>'.encode()


def fetch(claim: Claim) -> Response:
    route = claim.url.removeprefix(SITE)
    if route == "/robots.txt":
        return Response(
            200,
            f"User-agent: *\nDisallow: /private\nSitemap: {SITE}/sitemap-index.xml\n".encode(),
        )
    if route == "/sitemap-index.xml":
        return Response(200, sitemap("sitemapindex", ["/sitemap-child.xml.gz"]))
    if route == "/sitemap-child.xml.gz":
        return Response(200, gzip.compress(sitemap("urlset", ["/sitemap-only"])))
    if route == "/" and claim.attempt == 1:
        return Response(429, headers={"Retry-After": "7"})
    if route == "/":
        return html(
            '<title>Fixture</title><base href="/fleet//ships/"><base href="/wrong/">'
            '<a href="about">About</a>'
            '<a href="/catalog/a%2Fb">Encoded</a><a href="/catalog/a/b">Unencoded</a>'
            '<a href="/facet?b=2&amp;a=1">Facet</a><a href="/facet?a=1&amp;b=2">Variant</a>'
            '<a href="/legacy">Redirect</a><a href="/private">Robots exclusion</a>'
            '<a href="https://outside.test/">External</a>'
        )
    if route == "/legacy":
        return Response(301, headers={"Location": "/fleet//ships/about"})
    if route in {"/fleet//ships/about", "/catalog/a%2Fb", "/sitemap-only", "/facet?b=2&a=1"}:
        return html("<title>Target page</title>")
    if route == "/catalog/a/b":
        return Response(404)
    if route == "/facet?a=1&b=2":
        return Response(410)
    raise AssertionError(f"Unexpected fixture request: {claim.url}")


def run(path: Path, *, steps: int | None = None) -> dict:
    now = 0.0
    processed = 0
    with Crawl(path, PROFILE) as crawler:
        while steps is None or processed < steps:
            claim, next_poll = crawler.claim(now)
            if claim is None:
                if next_poll is None:
                    break
                now = next_poll
                continue
            crawler.finish(claim, fetch(claim), now)
            processed += 1
        return crawler.report()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="Optional SQLite path to keep and resume.")
    parser.add_argument("--steps", type=int, help="Pause after this many completed fixture requests.")
    args = parser.parse_args()
    if args.steps is not None and (args.steps < 1 or args.db is None):
        parser.error("--steps requires a positive value and --db")
    if args.db is None:
        with tempfile.TemporaryDirectory() as directory:
            report = run(Path(directory) / "crawl.sqlite")
    else:
        report = run(args.db, steps=args.steps)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["complete"] or args.steps is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
