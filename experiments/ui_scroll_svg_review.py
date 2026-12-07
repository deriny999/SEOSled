"""Supplemental installed-UI text visibility and SVG/HTML color-pair review.

This is bounded synthetic-fixture evidence, not a complete rendered pixel,
keyboard-only, screen-reader or WCAG audit. Keep the original incomplete
observations; do not promote a CSS color pair to unobscured text.
"""
from __future__ import annotations
import argparse,json
from collections import Counter
from pathlib import Path
from hashlib import sha256
from experiments.ui_quality_matrix import require_clean
from experiments.ui_incomplete_contrast import analyze as gradient_review,rgb,luminance,bound

SCRIPT=Path(__file__).with_name("ui_scroll_svg_probe.js")

def contrast_ratio(fg,bg):
    if fg is None or bg is None:raise ValueError("unrecognized opaque RGB")
    a,b=sorted((luminance(fg),luminance(bg)))
    return (b+.05)/(a+.05)

def html_pair(node):
    trail=node["trail"]
    if not trail or trail[0]["tag"]=="text" or trail[-1]["tag"]!="HTML":return None
    if any(tuple(v[k] for k in ("opacity","blend","filter","shadow"))!=("1","normal","none","none") for v in trail):return None
    fg=rgb(trail[0]["color"])
    if fg is None:return None
    for a in trail:
        if a["image"]!="none":return bound(node)
        if a["background"] in ("rgba(0, 0, 0, 0)","transparent"):continue
        bg=rgb(a["background"])
        return contrast_ratio(fg,bg) if bg is not None else bound(node)
    return None

def reached(witness):
    return (witness is not None and witness.get("kind")=="scroll"
        and witness.get("state")=="reachable" and type(witness.get("points")) is int
        and witness["points"]>0 and witness.get("visible")==witness["points"])

def review(result):
    require_clean(result)
    grad=gradient_review(result)
    counts=Counter();classified=Counter();weak=[];by_screen=Counter();minima={};unresolved=[]
    def add(key,value,threshold,row,node):
        if value is None:
            unresolved.append({"screen":row["screen"],"theme":row["theme"],"target":node["target"],"reason":key})
            return
        minima[key]=min(minima.get(key,value),value)
        classified[key]+=1
        if value<threshold:weak.append({"class":key,"ratio":value,"threshold":threshold,"target":node["target"]})
    for row in result["rows"]:
        by={(n["reason"],tuple(n["target"])):n for n in row["supplement"]}
        if len(by)!=len(row["supplement"]):raise ValueError("duplicate supplement witness")
        for issue in row["incomplete"]:
            if issue["id"]!="color-contrast":raise ValueError("unreviewed incomplete rule")
            for node in issue["details"]:
                data=node["checks"][0]["data"];reason=data["messageKey"];counts[reason]+=1
                if reason=="bgGradient":continue
                sup=by.pop((reason,tuple(node["target"])),None)
                if sup and sup["kind"]=="symbol":
                    if not (sup["hidden"] and sup["text"]=="\u2192" and sup["className"]=="nexus-compare-arrow"):
                        unresolved.append({"screen":row["screen"],"target":node["target"],"reason":"symbol"})
                    else:classified["decorative_symbol"]+=1
                    continue
                target=float(data["expectedContrastRatio"].split(":")[0])
                if sup and sup["kind"]=="svg":
                    if sup["opacity"]!=sup["fillOpacity"] or sup["opacity"]!="1":
                        unresolved.append({"screen":row["screen"],"target":node["target"],"reason":"svg_opacity"});continue
                    if sup["circle"] and sup["circle"]["opacity"]=="1":
                        add("svg_solid_circle",contrast_ratio(rgb(sup["fill"]),rgb(sup["circle"]["fill"])),target,row,node)
                    elif sup["edgeOverlapUnresolved"]:
                        add("svg_canvas_base_pair",contrast_ratio(rgb(sup["fill"]),rgb(sup["canvas"])),target,row,node)
                    else:unresolved.append({"screen":row["screen"],"target":node["target"],"reason":"svg_background"})
                    continue
                if reason=="elmPartiallyObscured":
                    if reached(sup):by_screen[row["screen"]]+=1
                    else:unresolved.append({"screen":row["screen"],"theme":row["theme"],"target":node["target"],"reason":"scroll_visibility"})
                add("html_ancestor_pair",html_pair(node),target,row,node)
        if by:raise ValueError("unmatched supplement witness")
    return {"states":len(result["rows"]),"gradient_review":grad,"reasons":dict(counts),
            "classified":dict(classified),"minima":minima,"weak_color_pairs":weak,
            "unresolved_witnesses":unresolved,"scroll_reachable":sum(by_screen.values()),
            "reachable_by_screen":dict(by_screen),"svg_edge_overlap_still_unresolved":classified["svg_canvas_base_pair"],
            "full_accessibility_claim":False}
def require_reviewed(v):
    g=v["gradient_review"]
    if (g["gradient"]!={"bound_pass":g["gradient_total"]} or g["aria_occurrences"]
        or not g["gradient_total"] or v["weak_color_pairs"] or v["unresolved_witnesses"]
        or v["scroll_reachable"]!=v["reasons"].get("elmPartiallyObscured",0)):
        raise ValueError("supplemental evidence gate")
    if sum(v["classified"].values())+g["gradient_total"]!=sum(v["reasons"].values()):
        raise ValueError("incomplete occurrence reconciliation")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--require-reviewed",action="store_true");a=p.parse_args()
    raw=a.receipt.read_bytes()
    v=review(json.loads(raw));v["source_sha256"]=sha256(raw).hexdigest()
    with a.output.open("x",encoding="utf-8") as f:json.dump(v,f,ensure_ascii=True,indent=2)
    print(json.dumps({k:v[k] for k in ("states","classified","minima","scroll_reachable","svg_edge_overlap_still_unresolved","source_sha256")}),flush=True)
    if a.require_reviewed:require_reviewed(v)
if __name__=="__main__":main()

