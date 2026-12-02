"""Paired offline audit of script-data recovery on the pinned WCXB corpus.

The candidate is compared with immutable dev.10 field digests; affected
documents additionally run through the exact current engine with the
standard-library raw-script matcher restored in this isolated experiment.
No browser script or network requests, no raw HTML or URLs in the report.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Response, inspect_response
from experiments.wcxb_review import ARCHIVE_SHA, FIELD_NAMES, HTML, digest, items, sha_file
from experiments.real_docs_archive_review import clean
from html_source import SourceHTMLParser, _ScriptEndSearch

BASELINE_SHA = "8103d7b6c7747036752961c0458828362fe284db3f96bd216ac2384fffc3843a"
LIMIT = 8 * 1024 * 1024


def observe(url, body):
    o = inspect_response(Claim(1, "page", url, 1, "wcxb"), Response(200, body, HTML),
                         True, max_document_bytes=LIMIT)
    if o.state != "done" or o.reason != "html":
        raise ValueError("unexpected parser outcome: " + o.reason)
    return o


def fields(o):
    d = o.data
    c = d["content"]
    result = {k: [clean(x) for x in d[k]] for k in ("titles", "descriptions", "h1", "meta_robots")}
    result.update(html_canonical_raw=[x["raw"] for x in d["canonical_evidence"]
                                     if x["source"] == "html" and x["applicable"]],
                  h2_count=c["h2"]["count"], image_count=c["images"]["count"],
                  image_alt_missing=c["images"]["alt_missing"], word_count=c["text"]["word_count"],
                  content_source=c["text"]["source"], text_sha256=c["text"]["fingerprint_sha256"],
                  raw_anchor_occurrences=dict(Counter(x.raw for x in o.references if x.relation == "link")))
    return result


def changed_keys(left, right, prefix=""):
    result = []
    for key in sorted(set(left) | set(right)):
        name = prefix + key
        a, b = left.get(key), right.get(key)
        if a == b:
            continue
        if key in {"content", "markup"} and isinstance(a, dict) and isinstance(b, dict):
            result.extend(changed_keys(a, b, name + "."))
        else:
            result.append(name)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path, help="Pinned dev.10 pages.jsonl")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if sha_file(args.baseline) != BASELINE_SHA:
        raise ValueError("unexpected saved baseline")
    saved = {}
    for line in args.baseline.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["member"] in saved:
            raise ValueError("duplicate saved member")
        saved[row["member"]] = row
    if len(saved) != 2008:
        raise ValueError("unexpected saved inventory")
    counts = Counter()
    changes = Counter()
    baseline_changes = Counter()
    details = []
    start = time.monotonic()
    search = _ScriptEndSearch.search
    altered = [0]

    def traced(matcher, data, pos=0):
        old = matcher.closing.search(data, pos)
        new = search(matcher, data, pos)
        if (old.start() if old else None) != (new.start() if new else None):
            altered[0] += 1
        return new

    for _, name, kind, meta, body in items(args.archive):
        record = saved.pop(name)
        if hashlib.sha256(body).hexdigest() != record["sha256"]:
            raise ValueError("archive member mismatch")
        counts["members"] += 1
        if record["state"] != "compared":
            counts["excluded_" + record["state"]] += 1
            continue
        counts["compared"] += 1
        altered[0] = 0
        with patch.object(_ScriptEndSearch, "search", traced):
            candidate = observe(meta["url"], body)
        projected = fields(candidate)
        different = [key for key in FIELD_NAMES
                     if digest(projected[key]) != record["fields"][key]["seosled_sha256"]]
        counts["field_checks"] += len(FIELD_NAMES)
        changes.update(different)
        if different:
            counts["changed_projection_members"] += 1
        if altered[0] or different:
            with patch.object(SourceHTMLParser, "set_cdata_mode", HTMLParser.set_cdata_mode):
                before = observe(meta["url"], body)
            prior = fields(before)
            baseline_changes.update(key for key in FIELD_NAMES
                                    if digest(prior[key]) != record["fields"][key]["seosled_sha256"])
            counts["paired_members"] += 1
            detail = {"member": name, "kind": kind, "matcher_changed_calls": altered[0],
                      "changed_projection": different, "changed_observation_keys": changed_keys(before.data, candidate.data),
                      "references_equal": before.references == candidate.references,
                      "reference_counts_before": dict(Counter(x.relation for x in before.references)),
                      "reference_counts_after": dict(Counter(x.relation for x in candidate.references)),
                      "text_words_before": prior["word_count"], "text_words_after": projected["word_count"]}
            details.append(detail)
        if counts["compared"] % 100 == 0:
            print(json.dumps({"compared": counts["compared"], "paired": counts["paired_members"],
                              "changed_projections": counts["changed_projection_members"]}), flush=True)
    if saved or counts["compared"] != 2002:
        raise ValueError("incomplete corpus")
    result = {"scope": __doc__.splitlines()[0], "archive_sha256": ARCHIVE_SHA,
              "baseline_sha256": BASELINE_SHA, "counts": dict(counts),
              "changed_fields": dict(changes), "restored_baseline_field_differences": dict(baseline_changes),
              "details": details, "seconds": round(time.monotonic()-start, 3)}
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != "details"}), flush=True)
    if baseline_changes:
        raise SystemExit("baseline no longer matches pinned observations")


if __name__ == "__main__":
    main()
