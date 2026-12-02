"""Generate the larger fresh-lab blueprint from the pinned 30-product seed."""
import argparse,json
from pathlib import Path

def scale(value):
    result=json.loads(json.dumps(value))
    steps=[s for s in result["steps"] if s["step"]=="runPHP"]
    if len(steps)!=1:raise ValueError("unexpected pilot blueprint")
    code=steps[0]["code"]
    for old,new in (
        ("for($i=1;$i<=3;$i++)","for($i=1;$i<=10;$i++)"),
        ("for($j=1;$j<=2;$j++)","for($j=1;$j<=3;$j++)"),
        ("for($i=1;$i<=30;$i++)","for($i=1;$i<=1050;$i++)"),
        ("$isvar=$i%5===0;","$isvar=$i%10===0;"),
        ("$parents[($i-1)%3],$cats[($i-1)%6]","$parents[intdiv(($i-1)%30,3)],$cats[($i-1)%30]"),
        ("'variation'=>get_permalink($ids[4])","'variation'=>get_permalink($ids[9]),'last'=>get_permalink($ids[count($ids)-1])"),
    ):
        if code.count(old)!=1:raise ValueError("unexpected seed identity")
        code=code.replace(old,new)
    steps[0]["code"]=code
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    value=json.loads(a.pilot.read_text(encoding="utf-8"))
    with a.output.open("x",encoding="utf-8") as f:json.dump(scale(value),f,ensure_ascii=True,indent=2)

if __name__=="__main__":main()
