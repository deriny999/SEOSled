"""Strict offline arbitration of one observed React.dev DOM locator variant.

The original two saved observations remain immutable. This accepts neither
arbitrary locator drift nor a changed link/image. The specific byte variants,
full parsed observations and every edge are verified against retained controls.
No production code or network policy is modified.
"""
from __future__ import annotations
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from dataclasses import replace
import json

from experiments.usgs_products26 import require

URL = "https://react.dev/blog/2020/12/21/data-fetching-with-react-server-components"
BATCH = 11
PART = "browser-01"
CONTROL_DIR = "react-docs-b11-locator-diagnostic-20261206"
SHORT_SHA = "74a2314928f7f7917d7fe0c61b6ec87f9ab6df9787630587aec85b7c19c70f06"
LONG_SHA = "ab8f2fb473673544dc76c144c982e79dfbfed3403e5ae1c7d34953716e791527"
PARSER_SHA = "da128d335befff1112d6f48e2a7c334348fc222edaf38ca7c57c8c3e16046eb5"
STYLE = "color:transparent"
IMAGE_PREFIX = 'class="block h-auto w-40 max-w-full dark:hidden" style="'
IMAGE_SUFFIX = '" src="/images/brand/react-foundation-light.svg">'
DELTA = 17


def digest(data):
    return sha256(data).hexdigest()


def raw_variant(short, long):
    """Exact one-attribute insertion; retain both real serializations."""
    require(len(short) == 50402 and len(long) == 50419, "locator raw size")
    require(digest(short) == SHORT_SHA and digest(long) == LONG_SHA,
            "locator raw identity")
    a, b = short.decode("utf-8"), long.decode("utf-8")
    marker = IMAGE_PREFIX + IMAGE_SUFFIX
    require(a.count(marker) == 1, "locator image identity")
    at = a.index(marker) + len(IMAGE_PREFIX)
    require(a[:at] + STYLE + a[at:] == b, "locator raw insertion")
    require(a.count("\n", 0, at) + 1 == 118, "locator raw line")
    return {"line": 118, "column": at - a.rfind("\n", 0, at) - 1,
            "inserted": STYLE, "characters": DELTA}


def scoped_delta(left, right):
    """Compare every field; permit only the witnessed one-page coordinate shift."""
    from experiments.react_docs_batch_chain import nontrace

    require(left[2] == right[2], "locator attempt difference")
    a = deepcopy(nontrace(left[0]))
    b = nontrace(right[0])
    require(len(a) == len(b), "locator task population")
    short = [t for t in a if t["kind"] == "page" and t["url"] == URL]
    long = [t for t in b if t["kind"] == "page" and t["url"] == URL]
    require(len(short) == len(long) == 1, "locator page identity")
    images = short[0]["observation"]["content"]["images"]["items"]
    other = long[0]["observation"]["content"]["images"]["items"]
    require(len(images) == len(other) == 3, "locator image population")
    require(images[2]["html_locator"] == {"line": 118, "column": 5060}
            and other[2]["html_locator"] == {"line": 118, "column": 5077},
            "locator image shift")
    images[2]["html_locator"] = dict(other[2]["html_locator"])
    require(a == b, "locator other task field difference")
    require(len(left[1]) == len(right[1]), "locator edge population")
    positions = []
    for x, y in zip(left[1], right[1]):
        if x == y:
            continue
        require(x[:7] == y[:7] and x[8] == y[8] and x[0] == "page"
                and x[1] == URL and x[3] == "link", "locator edge identity")
        c, d = json.loads(x[7]), json.loads(y[7])
        require(c.get("html_line") == d.get("html_line") == "118"
                and isinstance(c.get("html_column"), str)
                and isinstance(d.get("html_column"), str)
                and int(c["html_column"]) > 5010
                and int(d["html_column"]) - int(c["html_column"]) == DELTA,
                "locator edge shift")
        c["html_column"] = d["html_column"]
        require(c == d, "locator other edge context difference")
        positions.append(x[2])
    require(len(positions) == 25, "locator exact changed edge count")
    for data, size in ((left, 50402), (right, 50419)):
        task = next(t for t in data[0] if t["kind"] == "page" and t["url"] == URL)
        rendering = task["observation"]["rendering"]
        require(rendering["rendered_bytes"] == size
                and rendering["capture"]["final_url"] == URL
                and rendering["capture"]["reason"] == "captured"
                and rendering["status"] == "partial", "locator original capture")
    return {"page": URL, "image_index": 2, "image_count": 1,
            "edge_positions": positions, "edge_count": 25, "column_delta": DELTA}


def parsed_variant(source, raw, render_info, original):
    """Same raw DOM bytes must reproduce the original full fields and edges."""
    from crawler import Claim, inspect_response, origin
    from experiments.react_docs_batch_chain import nontrace

    info = deepcopy(render_info)
    info["rendered_bytes"] = len(raw)
    obs = inspect_response(Claim(1, "page", URL, 1, "locator-review"),
                           replace(source, rendered_html=raw, render_info=info))
    tasks = [t for t in nontrace(original[0]) if t["kind"] == "page" and t["url"] == URL]
    require(len(tasks) == 1 and obs.state == tasks[0]["state"]
            and obs.reason == tasks[0]["reason"], "locator parsed task identity")
    fields = {k: v for k, v in obs.data.items() if k not in ("rendering", "fetch_evidence")}
    require(fields == tasks[0]["observation"], "locator parsed task fields")
    refs = []
    for position, ref in enumerate(obs.references):
        ctx = deepcopy(ref.context)
        container = None
        if isinstance(ctx, dict) and isinstance(ctx.get("container"), str):
            container = ctx.pop("container")
        refs.append(("page", URL, position, ref.relation, ref.raw, ref.target,
                     int(origin(ref.target) == origin(URL)), ctx, container))
    old_edges = [(e[0], e[1], e[2], e[3], e[4], e[5], e[6],
                  json.loads(e[7]) if e[7] is not None else None, e[8])
                 for e in original[1] if e[1] == URL]
    require(refs == old_edges and len(refs) == 47, "locator parsed edge projection")
    return len(refs)


def review(root, index, part, left, right):
    """Only batch 11/group 01, with six actual sealed native/reference controls."""
    from experiments import react_docs_batch_chain as chain, react_docs_scale as scale
    from experiments.govuk_link_flag_delta import projection

    require(index == BATCH and part == PART, "locator adjudication scope")
    delta = scoped_delta(left, right)
    folder = Path(root) / CONTROL_DIR
    receipts = [(folder / f"same-byte-{v}.json").read_bytes() for v in chain.VERSIONS]
    require(receipts[0] == receipts[1] and digest(receipts[0]) == PARSER_SHA,
            "locator same-byte parser receipts")
    parsed = json.loads(receipts[0])
    require(len(parsed) == 12, "locator parser control population")
    _, _, pages, records, assets, _ = scale.load(*chain.paths(root), index, root,
                                                chain.destination(root, index))
    require(URL in pages and len(assets) == 19, "locator sealed source scope")
    witnesses = []
    for version in chain.VERSIONS:
        for run in range(1, 4):
            run_dir = folder / version / f"run-{run:02d}"
            short = (run_dir / "reference.html").read_bytes()
            long = (run_dir / "native.html").read_bytes()
            insertion = raw_variant(short, long)
            for file, raw in (("reference.html", short), ("native.html", long)):
                key = (run_dir / file).relative_to(folder).as_posix()
                require(parsed[key]["sha256"] == digest(raw), "locator parser input identity")
            ref = json.loads((run_dir / "reference.json").read_bytes())[URL]
            require(ref["address_verified"] and ref["fields"]["react_attached"]
                    and ref["served"].get(URL) == 1 and set(ref["served"]) <= {URL, *assets}
                    and ref["fields"]["raw_dom"].encode("utf-8") == short
                    and not ref["errors"], "locator independent DOM witness")
            info = json.loads((run_dir / "render-info.json").read_bytes())
            require(info["status"] == "partial" and info["capture"]["final_url"] == URL,
                    "locator native DOM witness")
            # Verify native capture was actually stored by the production crawler.
            fresh = projection(run_dir / "crawl.sqlite")
            def page(data):
                return ([t for t in chain.nontrace(data[0]) if t["url"] == URL],
                        [e for e in data[1] if e[1] == URL],
                        [a for a in data[2] if a[1] == URL])
            require(page(fresh) == page(right), "locator native durable witness")
            require(parsed_variant(records[URL], short, info, left) == 47
                    and parsed_variant(records[URL], long, info, right) == 47,
                    "locator reconstructed fields")
            witnesses.append({"interpreter": version, "run": run,
                              "native_sha256": LONG_SHA, "reference_sha256": SHORT_SHA})
    return {"schema": "react-docs-locator-arbitration-v1", **delta,
            "raw_insertion": insertion, "witnesses": witnesses,
            "same_byte_receipt_sha256": PARSER_SHA,
            "same_byte_documents": 12, "full_parsed_edges_each_variant": 47,
            "original_observations_preserved": True, "network_replay": 0}

