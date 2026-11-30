"""Durable scheduler + full analysis acceptance, sequential and offline.

All fixture input is synthetic. Retains both databases, snapshot, per-stage
logs and atomic machine-readable status. No writes to operator workspaces.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic

ROOT=Path(__file__).resolve().parents[1]


def stamp():
    return datetime.now(timezone.utc).isoformat()


def store(path,value):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(value,indent=2),encoding="utf-8")
    temp.replace(path)


def digest(path):
    sha=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):sha.update(chunk)
    return sha.hexdigest()


def run_stage(output,name,args,status):
    status.update(stage=name,stage_started=stamp())
    store(output/"status.json",status)
    start=monotonic()
    with (output/(name+".log")).open("w",encoding="utf-8") as log:
        proc=subprocess.run([sys.executable,"-B","-u",str(ROOT/"experiments"/(name+"_acceptance.py")),*args],
                            cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
    status.setdefault("stages",{})[name]={"exit_code":proc.returncode,"seconds":round(monotonic()-start,3)}
    store(output/"status.json",status)
    if proc.returncode:raise RuntimeError(name+" acceptance failed; inspect "+name+".log")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages",type=int,default=100000)
    p.add_argument("--lanes",type=int,choices=(2,4,8),default=4)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if not 500<=args.pages<=100000:p.error("fixture bounds 500..100000")
    output=args.output.resolve()
    if output==ROOT or ROOT in output.parents or output in ROOT.parents:p.error("output must be outside the source tree")
    output.mkdir(parents=True,exist_ok=False)
    durable=output/"durable";analysis=output/"analysis"
    snapshot=durable/"snapshot.json"
    status={"state":"running","started":stamp(),"pages":args.pages,"lanes":args.lanes,"synthetic":True}
    store(output/"status.json",status)
    try:
        run_stage(output,"durable",["--pages",str(args.pages),"--lanes",str(args.lanes),
                                   "--output",str(durable),"--snapshot",str(snapshot)],status)
        first=json.loads((durable/"result.json").read_text(encoding="utf-8"))
        assert first["digest_parity"] and first["committed_evidence_retained"]
        assert first["final_attempts"]==args.pages+1
        sha=digest(snapshot)
        run_stage(output,"analysis",["--source",str(snapshot),"--profile","deep","--scratch",str(output),
                                    "--output",str(analysis)],status)
        second=json.loads((analysis/"result.json").read_text(encoding="utf-8"))
        assert second["source_sha256"]==sha==digest(snapshot)
        assert second["pages"]==args.pages
        assert second["rule_results"]==sum(second["counts"].values())
        store(output/"result.json",{"durable":first,"analysis":second,"source_sha256":sha})
        status.update(state="passed",stage="complete",finished=stamp())
    except BaseException as exc:
        status.update(state="failed",error=type(exc).__name__+": "+str(exc),finished=stamp())
        raise
    finally:
        store(output/"status.json",status)


if __name__=="__main__":main()
