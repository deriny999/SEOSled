"""Single fixed runtime-script extension from a sealed offline React run.

The original failed browser receipt is evidence of blocked offline requests,
not permission for recursive discovery. Only its eight exact typed scripts
may be acquired here; original documents and eleven assets are never refetched.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
from unittest.mock import patch

from experiments import react_docs_assets as base

PRIMARY_COUNT = 11
COUNT = 8
MAX_TOTAL = 16 * 1024**2
MAX_SECONDS = 240
MAX_REFERENCE = 8 * 1024**2


def selection(source_root, primary_assets_root, reference_path,
              source_sha, primary_sha, reference_sha):
    """Validate all parent evidence and return records, pages, primary, extras."""
    records, pages, primary = base.load(source_root, primary_assets_root,
                                        source_sha, primary_sha)
    base.require(len(pages) == 3 and len(primary) == PRIMARY_COUNT,
                 "runtime parent population")
    base.require(isinstance(reference_sha, str)
                 and re.fullmatch(r"[0-9a-f]{64}", reference_sha),
                 "explicit reference SHA-256 required")
    raw = base.bounded(Path(reference_path), MAX_REFERENCE)
    base.require(base.digest(raw) == reference_sha, "reference checksum")
    reference = json.loads(raw)
    base.require(isinstance(reference, dict) and set(reference) == set(pages),
                 "reference page population")
    extras = {}
    for page in pages:
        row = reference[page]
        base.require(isinstance(row, dict) and row.get("address_verified") is True
                     and isinstance(row.get("served"), dict)
                     and row["served"].get(page) == 1
                     and set(row["served"]) <= {page, *primary}
                     and all(type(n) is int and n > 0 for n in row["served"].values())
                     and isinstance(row.get("blocked"), list), "verified reference attribution")
        for blocked in row["blocked"]:
            base.require(isinstance(blocked, dict) and set(blocked) == {"url", "type"}
                         and isinstance(blocked["url"], str)
                         and isinstance(blocked["type"], str), "blocked request receipt")
            url = blocked["url"]
            if blocked["type"] == "script" and base.source.asset_kind(url) == "script":
                base.require(url not in primary, "runtime asset overlaps primary capture")
                extras[url] = "script"
    base.require(len(extras) == COUNT, "fixed runtime script population")
    return records, pages, primary, dict(sorted(extras.items()))


@contextmanager
def scoped(source_root, source_sha, primary_sha, reference_sha,
           records, pages, primary, extras):
    original_scope, original_robots = base.scope, base.robots
    expected_root = Path(source_root).resolve()
    union = dict(sorted({**primary, **extras}.items()))

    def sealed(root, expected):
        base.require(Path(root).resolve() == expected_root and expected == source_sha,
                     "runtime source binding")
        return records, pages, extras

    def scope(expected, selected_pages, selected_assets):
        base.require(expected == source_sha and selected_pages == pages
                     and selected_assets == extras, "runtime scope selection")
        plan = original_scope(expected, selected_pages, selected_assets)
        plan.update(
            schema="react-docs-runtime-assets-v1",
            primary_assets_manifest_sha256=primary_sha,
            reference_sha256=reference_sha,
            primary_assets=primary,
            robots_scope=[*pages, *union],
        )
        return plan

    def robots(body, urls):
        base.require(urls == [*pages, *extras], "runtime robots scope")
        delay = original_robots(body, urls)
        # The base gate has checked all documents + eight new scripts.
        # The fresh policy must also permit every previously captured asset.
        from protego import Protego
        from robots_rfc9309 import RobotsPolicy
        text = body.decode("utf-8-sig", errors="strict")
        independent = Protego.parse(text)
        native = RobotsPolicy.parse(text, base.TOKEN)
        base.require(all(independent.can_fetch(u, base.TOKEN) and native.can_fetch(u)
                         for u in primary), "fresh robots denies primary asset")
        return delay

    with patch.multiple(base, sealed_source=sealed, scope=scope, robots=robots,
                        MAX_ASSETS=COUNT, MAX_TOTAL=MAX_TOTAL, MAX_SECONDS=MAX_SECONDS):
        yield


def capture(source_root, primary_assets_root, reference_path, out,
            source_sha, primary_sha, reference_sha):
    values = selection(source_root, primary_assets_root, reference_path,
                       source_sha, primary_sha, reference_sha)
    with scoped(source_root, source_sha, primary_sha, reference_sha, *values):
        base.capture(source_root, out, source_sha)


def load(source_root, primary_assets_root, reference_path, runtime_root,
         source_sha, primary_sha, reference_sha, runtime_sha):
    records, pages, primary, extras = selection(
        source_root, primary_assets_root, reference_path, source_sha, primary_sha, reference_sha)
    with scoped(source_root, source_sha, primary_sha, reference_sha,
                records, pages, primary, extras):
        observed, observed_pages, observed_extras = base.load(
            source_root, runtime_root, source_sha, runtime_sha)
    base.require(observed_pages == pages and observed_extras == extras
                 and not set(primary).intersection(extras), "runtime merge scope")
    combined = {**records, **observed}
    assets = dict(sorted({**primary, **extras}.items()))
    base.require(set(combined) == {base.source.ROBOTS, *pages, *assets},
                 "runtime joined population")
    return combined, pages, assets


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "primary-assets", "reference", "root"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("source-sha256", "primary-sha256", "reference-sha256"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        parser.error("runtime capture requires explicit --live")
    capture(args.source, args.primary_assets, args.reference, args.root,
            args.source_sha256, args.primary_sha256, args.reference_sha256)
