"""Read-only supplemental contrast bounds for known, reviewed hero gradients.

This deliberately does not certify arbitrary CSS, occlusion, images, or
the accessibility tree. Unrecognized layers remain unresolved.
"""
from __future__ import annotations
import argparse,json,re,math
from pathlib import Path
from collections import Counter
from hashlib import sha256
from experiments.ui_quality_matrix import require_clean

# Explicit computed-style signatures from the actual installed Dev.32 review.
# All stops use legacy sRGB colors, opaque endpoints or a transparent overlay
# over an opaque base. Each component is bounded by the listed upper value.
GRADIENTS={
 ("linear-gradient(175deg, rgb(23, 32, 57) 0%, rgb(17, 25, 44) 100%)","rgba(0, 0, 0, 0)"):(23,32,57),
 ("radial-gradient(at 85% 15%, rgb(52, 63, 131) 0%, rgba(0, 0, 0, 0) 56%), linear-gradient(120deg, rgb(24, 34, 62), rgb(32, 41, 80))","rgba(0, 0, 0, 0)"):(52,63,131),
 ("radial-gradient(at 100% 0%, rgb(52, 67, 119) 0%, rgba(0, 0, 0, 0) 63%), none","rgb(32, 41, 71)"):(52,67,119),
 ("radial-gradient(at 95% 5%, rgb(37, 71, 70), rgba(0, 0, 0, 0) 65%), none","rgb(32, 41, 71)"):(37,71,71),
}
SAFE_PAINT=("1","normal","none","none")
def rgb(s):
    m=re.fullmatch(r"rgb\((\d+), (\d+), (\d+)\)",s)
    return tuple(map(int,m.groups())) if m and all(int(x)<=255 for x in m.groups()) else None
def luminance(c):
    def channel(n):
        v=n/255
        return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
    return sum(w*channel(n) for w,n in zip((.2126,.7152,.0722),c))
def bound(node):
    trail=node["trail"]
    if not trail:return None
    fg=rgb(trail[0]["color"])
    if fg is None:return None
    above=[]
    for a in trail:
        if tuple(a[k] for k in ("opacity","blend","filter","shadow"))!=SAFE_PAINT:return None
        if a["image"]!="none":
            bg=GRADIENTS.get((a["image"],a["background"]))
            if bg is None:return None
            break
        if a["background"] in ("rgba(0, 0, 0, 0)","transparent"):continue
        # Only the actual reviewed translucent welcome button is allowed.
        if a["cls"]=="visual-ghost" and a["background"]=="rgba(255, 255, 255, 0.04)":above.append(.04)
        else:return None
    else:return None
    for alpha in reversed(above):
        bg=tuple(math.ceil(n*(1-alpha)+255*alpha) for n in bg)
    if not all(f>=b for f,b in zip(fg,bg)):return None
    return (luminance(fg)+.05)/(luminance(bg)+.05)
def analyze(result):
    require_clean(result)
    reasons=Counter();gradient=Counter();unresolved=Counter();aria=Counter();weak=[]
    minimum=None;known=0
    for row in result["rows"]:
        for issue in row["incomplete"]:
            if len(issue.get("details",[]))!=issue["nodes"]:
                raise ValueError("missing detailed incomplete population")
            for node in issue["details"]:
                if issue["id"]=="aria-prohibited-attr":
                    aria[str(node["target"])]+=1;continue
                if issue["id"]!="color-contrast":
                    unresolved[issue["id"]]+=1;continue
                if len(node["checks"])!=1:raise ValueError("unexpected contrast check population")
                data=node["checks"][0]["data"];reason=data["messageKey"];reasons[reason]+=1
                if reason!="bgGradient":
                    unresolved[reason]+=1;continue
                value=bound(node)
                target=float(data["expectedContrastRatio"].split(":")[0])
                if value is None:
                    gradient["unresolved"]+=1;continue
                known+=1
                minimum=value if minimum is None else min(minimum,value)
                if value+1e-10>=target:
                    gradient["bound_pass"]+=1
                else:
                    gradient["bound_insufficient"]+=1
                    weak.append({"screen":row["screen"],"theme":row["theme"],"viewport":row["viewport"],"target":node["target"],"lower_bound":round(value,4),"required":target})
    return {"states":len(result["rows"]),"gradient":dict(gradient),"gradient_total":reasons["bgGradient"],
            "known_gradient_bounds":known,"minimum_known_gradient_bound":round(minimum,4) if minimum is not None else None,
            "contrast_reasons":dict(reasons),"other_unresolved":dict(unresolved),
            "aria_occurrences":sum(aria.values()),"aria_targets":dict(aria),"weak_bounds":weak,
            "full_accessibility_claim":False}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--receipt",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--require-gradient-clean",action="store_true");a=p.parse_args()
    raw=a.receipt.read_bytes();v=analyze(json.loads(raw));v["source_sha256"]=sha256(raw).hexdigest()
    with a.output.open("x",encoding="utf-8") as f:json.dump(v,f,ensure_ascii=True,indent=2)
    print(json.dumps({k:x for k,x in v.items() if k!="weak_bounds"}),flush=True)
    if a.require_gradient_clean and (v["gradient"].get("bound_insufficient") or v["gradient"].get("unresolved") or not v["gradient_total"] or v["aria_occurrences"]):
        raise ValueError("gradient or ARIA supplemental gate")
if __name__=="__main__":main()

