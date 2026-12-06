"""Independent selected rules for the two archived facet populations.

Accept only the reviewed preconnect-only HTTP Link grammar in addition to the
existing canonical oracle grammar; withhold every other unreviewed header.
No source acquisition or live indexability claim.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import re,json
from urllib.parse import urlsplit
from experiments import commoncrawl_faceted_review as facets
from experiments import commoncrawl_ikea_rule_review as rules
from experiments.usgs_products26 import require

PRECONNECT=re.compile(r'<https://[A-Za-z0-9.-]+/?>[ \t]*;[ \t]*rel[ \t]*=[ \t]*(?:preconnect|"preconnect")(?:[ \t]*;[ \t]*crossorigin)?',re.I)
def header_scope(lines):
    from experiments.govuk_rule_review import canonical_oracle_header_scope
    if canonical_oracle_header_scope(lines):return True
    return bool(lines) and all(all(PRECONNECT.fullmatch(p.strip()) is not None for p in line.split(",")) for line in lines)

def run(root,stage,version):
    import sys
    require(sys.version_info[:2]==((3,14) if version=="py314" else (3,11)),"actual interpreter")
    docs,*_=facets.load(root,stage)
    for host in facets.pair.HOSTS:
        rules.run({u:d for u,d in docs.items() if urlsplit(u).netloc==host},
            facets.review_path(root,stage,host,version),
            root/f"commoncrawl-faceted-{stage}-{host.split('.')[1]}-rules-v2-{version}.json",
            canonical_header_scope=header_scope)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--stage",choices=("pilot","full"),required=True)
    p.add_argument("--version",choices=facets.V,required=True);a=p.parse_args();run(a.root,a.stage,a.version)
