"""Find bounded literal dependencies in a pinned public ECharts Git checkout.

Outputs only paths present in the supplied pinned tree. No requests, execution,
or upstream hooks. This conservative inventory is not a full JS dependency
resolver; missing dynamic/external dependencies must remain explicit.
"""
import argparse,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_archive_pilot import sha,gitsha
TREE_SHA="3d13cb61a02887d46a6609fb708908081011c37a2c46622afaad8a630a067349"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tree",type=Path,required=True)
    p.add_argument("--checkout",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    raw=a.tree.read_bytes();assert sha(raw)==TREE_SHA
    t=json.loads(raw);assert not t["truncated"]
    inventory={x["path"]:x for x in t["tree"] if x["type"]=="blob"}
    names=sorted(x for x in inventory if re.fullmatch(r"examples/examples/js/[A-Za-z0-9_-]+\.js",x))
    assert len(names)==297
    selected=set()
    for name in names:
        path=(a.checkout/name).resolve()
        assert a.checkout.resolve() in path.parents
        data=path.read_bytes();assert len(data)==inventory[name]["size"] and gitsha(data)==inventory[name]["sha"]
        for value in re.findall(r"""["']([^"'\r\n]{1,250})["']""",data.decode("utf-8-sig")):
            if not re.search(r"\.(?:json|csv|geojson|png|jpe?g|svg|js|webp|txt|bin|wasm|glb|gltf)(?:[?#].*)?$",value,re.I):continue
            value=value.split("?")[0].split("#")[0]
            matches=[]
            for prefix in ("","examples/","examples/data/","en/"):
                candidate=prefix+value.removeprefix("https://echarts.apache.org/").lstrip("/")
                if candidate in inventory:matches.append(candidate)
            if len(matches)==1 and inventory[matches[0]]["size"]<=4*1024*1024:
                selected.add(matches[0])
    assert sum(inventory[x]["size"] for x in selected)<=32*1024*1024
    with a.output.open("x",encoding="utf-8") as f:json.dump(sorted(selected),f,indent=2)
    print(json.dumps({"example_scripts":len(names),"selected":len(selected),"bytes":sum(inventory[x]["size"] for x in selected)}))
if __name__=="__main__":main()
