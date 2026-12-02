"""Paired WCXB audit of legacy textarea/xmp mode, no network or DOM execution.

The same archived bytes are inspected with and without the new mode on the
same older Python. The modern interpreter does not need the compatibility
path. Do not treat arbitrary parser differences as verified improvements.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import origin
from html_source import SourceHTMLParser, _LEGACY_TEXT_TAGS, _LegacyTextEnd
from experiments.wcxb_review import ARCHIVE_SHA, items
from experiments.script_source_corpus_review import observe, fields, changed_keys

PATTERN = re.compile(br"<(?:textarea|xmp)(?=[\t\n\r\f />])", re.I|re.ASCII)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if _LEGACY_TEXT_TAGS != frozenset(("textarea","xmp")):
        raise ValueError("run this paired review on the affected older Python")
    counts=Counter()
    details=[]
    field_differences=Counter()
    original=SourceHTMLParser.set_cdata_mode
    entered=Counter()
    def traced(parser,elem,*args,**kwargs):
        original(parser,elem,*args,**kwargs)
        if isinstance(parser.interesting,_LegacyTextEnd):
            entered[elem]+=1
    start=time.monotonic()
    for _,name,kind,meta,body in items(a.archive):
        counts["members"]+=1
        if not PATTERN.search(body):
            continue
        counts["selected"]+=1
        url=meta.get("url")
        try: valid=isinstance(url,str) and origin(url) is not None and len(url)<=8192 and not any(ord(x)<32 for x in url)
        except ValueError: valid=False
        if not valid:
            counts["invalid_or_missing_url"]+=1
            continue
        entered.clear()
        with patch.object(SourceHTMLParser,"set_cdata_mode",traced):
            after=observe(url,body)
        # Disabling only the added CDATA element names restores the old
        # source-event path; all other current semantics stay identical.
        with patch.object(SourceHTMLParser,"CDATA_CONTENT_ELEMENTS",HTMLParser.CDATA_CONTENT_ELEMENTS):
            before=observe(url,body)
        counts["compared"]+=1
        counts["field_checks"]+=12
        if entered: counts["mode_entered_documents"]+=1
        left,right=fields(before),fields(after)
        changes=[k for k in left if left[k]!=right[k]]
        field_differences.update(changes)
        if before==after:
            continue
        counts["changed_documents"]+=1
        # References are retained locally only as counts. Store no real URL
        # or page contents in summary. Differences require adjudication.
        brefs=Counter((r.relation,r.raw) for r in before.references)
        arefs=Counter((r.relation,r.raw) for r in after.references)
        row={"member":name,"kind":kind,"body_sha256":hashlib.sha256(body).hexdigest(),
             "mode_calls":dict(entered),"changed_fields":changes,
             "changed_observation_keys":changed_keys(before.data,after.data),
             "references_equal":before.references==after.references,
             "removed_relations":dict(Counter(k[0] for k,n in (brefs-arefs).items() for _ in range(n))),
             "added_relations":dict(Counter(k[0] for k,n in (arefs-brefs).items() for _ in range(n))),
             "words_before":left["word_count"],"words_after":right["word_count"]}
        details.append(row)
        if not entered:
            raise ValueError("unexpected change outside compatibility mode")
    if counts["members"]!=2008 or counts["selected"]!=341:
        raise ValueError("unexpected archive selection")
    result={"scope":__doc__.splitlines()[0],"archive_sha256":ARCHIVE_SHA,
            "python":sys.version.split()[0],"counts":dict(counts),
            "field_differences":dict(field_differences),"details":details,
            "seconds":round(time.monotonic()-start,3)}
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k!="details"}),flush=True)

if __name__=="__main__":
    main()
