"""Verify a paired WCXB field delta and arbitrate every changed text projection.

Run select first, then wcxb_text_browser_review.py on the generated selection,
then audit with that browser result. Keep all input/output artifacts outside Git.
The original lxml metric is retained: a changed field may be closer to Chromium
even when its lxml agreement decreases.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.wcxb_review import ARCHIVE_SHA, digest, sha_file

TEXT_FIELDS = {"content_source": "source", "word_count": "words", "text_sha256": "sha256"}


def read_review(directory):
    result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
    if result["archive_sha256"] != ARCHIVE_SHA or result["split"] != "all":
        raise ValueError("expected the pinned full WCXB archive")
    rows = [json.loads(line) for line in
            (directory / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    indexed = {row["member"]: row for row in rows}
    if len(rows) != len(indexed) or result["counts"]["members"] != len(rows):
        raise ValueError("duplicate or missing review rows")
    return result, indexed


def field_values_match(fields, projection):
    return all(fields[key]["seosled_sha256"] == digest(projection[value])
               for key, value in TEXT_FIELDS.items())


def select_changes(before, after):
    old_result, old = read_review(before)
    new_result, new = read_review(after)
    if old_result["limit_mib"] != new_result["limit_mib"] or old.keys() != new.keys():
        raise ValueError("review profiles or members differ")
    transitions, changed_fields = Counter(), Counter()
    changed = []
    for name, a in old.items():
        b = new[name]
        if a["sha256"] != b["sha256"] or a["state"] != b["state"]:
            raise ValueError("different archive bytes or coverage: " + name)
        if a["state"] != "compared":
            if a["state"] != "no_url":
                raise ValueError("unexpected unobserved member: " + name)
            continue
        if a["fields"].keys() != b["fields"].keys():
            raise ValueError("field sets differ: " + name)
        changed_here = []
        for key, av in a["fields"].items():
            bv = b["fields"][key]
            if av["independent_sha256"] != bv["independent_sha256"]:
                raise ValueError("independent reference changed: " + name)
            if av["state"] != bv["state"]:
                transitions[key + ":" + av["state"] + "->" + bv["state"]] += 1
            if av["seosled_sha256"] != bv["seosled_sha256"]:
                changed_fields[key] += 1
                changed_here.append(key)
        if changed_here:
            changed.append({"member": name, "kind": a["kind"], "fields": changed_here})
    if not changed or len(changed) > 100 or set(changed_fields) - set(TEXT_FIELDS):
        raise ValueError("unexpected non-text, empty or oversized delta")
    summary = {
        "archive_sha256": ARCHIVE_SHA,
        "before_review_sha256": sha_file(before / "pages.jsonl"),
        "after_review_sha256": sha_file(after / "pages.jsonl"),
        "compared": new_result["counts"]["compared"],
        "changed_fields": dict(changed_fields),
        "lxml_transitions": dict(transitions),
        "before_lxml_different_pages": old_result["counts"]["pages_with_difference"],
        "after_lxml_different_pages": new_result["counts"]["pages_with_difference"],
        "changed_members": changed,
    }
    return summary, old, new


def audit_browser(summary, old, new, browser_result):
    data = json.loads(browser_result.read_text(encoding="utf-8"))
    rows = {row["member"]: row for row in data["rows"]}
    expected = {row["member"] for row in summary["changed_members"]}
    if (set(rows) != expected or len(rows) != len(data["rows"])
            or data["errors"] or data["selected"] != len(expected)):
        raise ValueError("browser arbitration does not cover the full delta")
    transitions = Counter()
    cases = []
    for name in sorted(expected):
        row = rows[name]
        if not field_values_match(new[name]["fields"], row["production"]):
            raise ValueError("browser review used a different candidate: " + name)
        ref = row["chromium"]
        was_match = field_values_match(old[name]["fields"], ref)
        is_match = field_values_match(new[name]["fields"], ref)
        if row["match"] != is_match:
            raise ValueError("browser match classification differs: " + name)
        transition = ("match" if was_match else "different") + "->" + ("match" if is_match else "different")
        transitions[transition] += 1
        cases.append({"member": name, "transition": transition, "chromium": ref})
    summary["browser_result_sha256"] = sha_file(browser_result)
    summary["browser_transitions"] = dict(transitions)
    summary["browser_cases"] = cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "audit"))
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--browser-result", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary, old, new = select_changes(args.before, args.after)
    if args.mode == "select":
        # The browser reviewer records the historical triage fields but does
        # not consume them for extraction. Actual before hashes remain in
        # the sealed paired reviews, not fabricated numeric placeholders.
        result = {"paired_delta": summary, "rows": [
            {"member": row["member"], "kind": row["kind"],
             "state": "changed_candidate", "production": None, "lxml": None}
            for row in summary["changed_members"]
        ]}
    else:
        if args.browser_result is None:
            parser.error("audit requires --browser-result")
        audit_browser(summary, old, new, args.browser_result)
        result = summary
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(summary, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
