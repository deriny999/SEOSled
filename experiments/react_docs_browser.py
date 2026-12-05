"""Matched-policy offline React documentation hydration pilot.

The independent witness concerns the main documentation DOM. Embedded
Sandpack execution and blocked resources remain separate, explicit limits.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments import agenty_browser_review as browser_review
from experiments import react_docs_pilot as source
from experiments import react_docs_assets as assets_capture
from experiments.usgs_products26 import encoded, require
from crawler_cli import VERSION

PROJECT = browser_review.PROJECT.replace(
    "const attached=nodes.some(n=>Object.keys(n).some(k=>k.startsWith('__reactFiber$')||k.startsWith('__reactProps$')));",
    """const hasReact=n=>!!n&&Object.keys(n).some(k=>k.startsWith('__reactFiber$')||k.startsWith('__reactProps$'));
 const main=document.querySelector('main');
 const heading=main&&main.querySelector('h1');
 const links=main?[...main.querySelectorAll('a[href]')]:[];
 const attached=hasReact(main)&&hasReact(heading)&&links.some(hasReact);"""
)


def accepted_comparison(comparison, count, positive_pages):
    counts = comparison["counts"]
    return (
        count > 0 and positive_pages == count
        and all(counts.get(field + ":match") == count for field in browser_review.FIELDS)
        and counts.get("native_verified") == count
        and counts.get("reference_verified") == count
        and counts.get("reference_react") == count
        and comparison["different_pages"] == 0
    )


def run(source_root, assets_root, source_sha, assets_sha, out, *,
        runtime_root=None, runtime_sha=None, reference_path=None, reference_sha=None):
    require("const hasReact=" in PROJECT, "documentation attachment witness")
    extension = (runtime_root, runtime_sha, reference_path, reference_sha)
    require(all(value is not None for value in extension) or all(value is None for value in extension),
            "complete runtime extension binding required")
    if runtime_root is None:
        records, pages, assets = assets_capture.load(source_root, assets_root, source_sha, assets_sha)
    else:
        from experiments import react_docs_runtime_assets as runtime_assets
        records, pages, assets = runtime_assets.load(
            source_root, assets_root, reference_path, runtime_root,
            source_sha, assets_sha, reference_sha, runtime_sha)
    out.mkdir(parents=True, exist_ok=False)
    with patch.multiple(browser_review, BASE=source.BASE, ROBOTS=source.ROBOTS,
                        UA=source.collector.AGENT, PROJECT=PROJECT):
        reference = browser_review.reference(records, pages, assets, out)
        snapshot, ledger = browser_review.production(records, pages, assets, out)
        rows, comparison = browser_review.compare(records, pages, reference, snapshot)
    source_bodies = {url: sha256(records[url].body).hexdigest() for url in pages}
    fields = browser_review.FIELDS
    count = len(pages)
    counts = comparison["counts"]
    positive_pages = sum(
        any(value.strip() for value in row["fields"]["titles"])
        and any(value.strip() for value in row["fields"]["h1"])
        and bool(row["fields"]["anchors"])
        for row in reference.values()
    )
    accepted = accepted_comparison(comparison, count, positive_pages)
    result = {
        "engine": VERSION,
        "source_manifest_sha256": source_sha,
        "asset_manifest_sha256": assets_sha,
        "runtime_asset_manifest_sha256": runtime_sha,
        "runtime_reference_sha256": reference_sha,
        "source_body_sha256": source_bodies,
        "pages": count,
        "sealed_assets": len(assets),
        "sealed_asset_types": dict(Counter(assets.values())),
        "reference_document_attachment_pages": counts.get("reference_react", 0),
        "reference_nonempty_document_pages": positive_pages,
        "attachment_witness": "main + main h1 + at least one main link",
        "native_document_attachment": "not_measured",
        "matched_policy_dom_accepted": accepted,
        "comparison": comparison,
        "native_fixture_ledger": ledger,
        "network_replay": 0,
        "embedded_examples": "not_accepted",
        "representative_sample": False,
    }
    (out / "pages.json").write_bytes(encoded(rows))
    (out / "summary.json").write_bytes(encoded(result))
    print(json.dumps(result), flush=True)
    require(accepted, "reference attachment / stored DOM comparison not accepted; receipts preserved")
    receipt = {
        "accepted": True,
        "claim": "stored DOM/SEO parity with a client-attached reference under declared dependencies",
        "native_document_attachment": "not_measured",
        "source_manifest_sha256": source_sha,
        "asset_manifest_sha256": assets_sha,
        "runtime_asset_manifest_sha256": runtime_sha,
        "runtime_reference_sha256": reference_sha,
        "summary_sha256": sha256((out / "summary.json").read_bytes()).hexdigest(),
        "compared_field_families": count * len(fields),
        "render_states": comparison["render_states"],
        "network_replay": 0,
    }
    (out / "acceptance.json").write_bytes(encoded(receipt))
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--assets", type=Path, required=True)
    p.add_argument("--source-sha256", required=True)
    p.add_argument("--assets-sha256", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--runtime-assets", type=Path)
    p.add_argument("--runtime-sha256")
    p.add_argument("--runtime-reference", type=Path)
    p.add_argument("--runtime-reference-sha256")
    a = p.parse_args()
    run(a.source, a.assets, a.source_sha256, a.assets_sha256, a.output,
        runtime_root=a.runtime_assets, runtime_sha=a.runtime_sha256,
        reference_path=a.runtime_reference, reference_sha=a.runtime_reference_sha256)
