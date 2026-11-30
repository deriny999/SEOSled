"""Full offline analysis/export acceptance on frozen synthetic crawl snapshots.

Fixture generation and import are measured separately from analysis.
All analysis/export stages are actual production paths. RSS is process peak
to the named checkpoint, not a sum of stage peaks. No external network.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.analytics_bench import peak_rss
from workspace_app.catalog import Workspace,sha256
from workspace_app.artifacts import import_snapshot
from workspace_app.worker import process_one
from workspace_app.findings_store import open_index
from crawler_cli import VERSION

SEED="https://fixture.test/"
EXPORTS=("findings.csv","developer.csv","analysis.xlsx","share.xlsx","client.pdf","share.json")
SEMANTIC_FILES=("audit.json","pages.csv","links.csv","link-issues.csv","sitemap.csv","resources.csv",
                "dashboard.html","findings.csv","developer.csv","share.json")


def measure_snapshot(source,root,profile):
    ws=Workspace(root)
    project=ws.create_project("Synthetic acceptance")
    site=ws.create_site(project["id"],"Fixture",SEED,{"probe_sitemap":False,"request_interval":.1,
                       "analysis_profile":profile,"resources":False})
    t=monotonic()
    run=import_snapshot(ws,site["id"],source)
    import_s=monotonic()-t
    assert run["state"]=="imported"
    frozen=sha256(ws.snapshot(run))
    row=ws.queue_analysis(run["id"],profile)
    checkpoints=[]
    # Observe stages without changing the implementation being measured.
    import workspace_app.artifacts as artifacts
    import workspace_app.findings_store as store
    import professional_exports as exports
    def instrument(module,name):
        if not hasattr(module,name):return
        original=getattr(module,name)
        def wrapped(*args,**kwargs):
            begin=monotonic()
            try:return original(*args,**kwargs)
            finally:
                checkpoints.append({"stage":name,"seconds":monotonic()-begin,"peak_rss_bytes":peak_rss()})
        setattr(module,name,wrapped)
    instrument(artifacts,"build_bundle")
    instrument(artifacts,"load_bundle_source")
    instrument(artifacts,"write_bundle")
    instrument(artifacts,"_analysis_index")
    instrument(store,"build_index")
    instrument(exports,"export_all")
    t=monotonic()
    assert process_one(ws)
    elapsed=monotonic()-t
    analysis=ws.get("analysis",row["id"])
    assert analysis["state"]=="ready",(analysis["state"],analysis.get("error"))
    summary=analysis["summary"];folder=ws.analysis_dir(analysis)
    for name in EXPORTS:
        assert summary["exports"][name]["state"]=="ready",(name,summary["exports"][name])
        assert (folder/name).is_file() and (folder/name).stat().st_size>0
    assert sha256(ws.snapshot(run))==frozen
    with open_index(folder/"findings.sqlite") as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        count=db.execute("SELECT COUNT(*) FROM result").fetchone()[0]
        assert count==sum(summary["findings"]["counts"].values())
        digest=hashlib.sha256()
        for record in db.execute("SELECT * FROM result ORDER BY id"):
            digest.update(json.dumps(list(record),ensure_ascii=False,separators=(",",":")).encode()+b"\n")
        findings_digest=digest.hexdigest()
    # Ensure actual Excel/PDF artifacts are valid, not only nonempty.
    from openpyxl import load_workbook
    wb=load_workbook(folder/"analysis.xlsx",read_only=True,data_only=True)
    try:
        assert wb.sheetnames==["Сводка","Покрытие правил","Задачи разработчику","Находки"]
        finding_count=sum(1 for _ in wb["Находки"].values)-1
        assert finding_count==summary["findings"]["counts"]["FAIL"],finding_count
    finally:wb.close()
    with (folder/"client.pdf").open("rb") as stream:assert stream.read(5)==b"%PDF-"
    assert SEED not in (folder/"share.json").read_text(encoding="utf-8")
    files={p.name:p.stat().st_size for p in folder.iterdir() if p.is_file()}
    digests={name:sha256(folder/name) for name in SEMANTIC_FILES if (folder/name).is_file()}
    result={"version":VERSION,"phase":"full_offline_analysis_export","profile":profile,
            "source_sha256":sha256(source),"pages":summary["pages"],
            "import_seconds":import_s,"analysis_seconds":elapsed,
            "peak_rss_bytes":peak_rss(),"rule_results":count,"counts":summary["findings"]["counts"],
            "groups":summary["findings"]["groups"],"stage_checkpoints":checkpoints,
            "analysis_files_bytes":sum(files.values()),"workspace_bytes":sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
            "files":files,"digests":digests,"findings_digest":findings_digest}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--scratch",type=Path,required=True)
    p.add_argument("--profile",choices=("quick","standard","deep"),default="deep")
    p.add_argument("--output",type=Path,help="Retain workspace and acceptance result in a new directory")
    args=p.parse_args()
    if args.output is not None:
        output=args.output.resolve()
        output.mkdir(parents=True,exist_ok=False)
        result=measure_snapshot(args.source.resolve(),output/"workspace",args.profile)
        (output/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
        print(json.dumps(result,indent=2),flush=True)
    else:
        with TemporaryDirectory(dir=args.scratch,prefix="analysis-acceptance-") as tmp:
            print(json.dumps(measure_snapshot(args.source.resolve(),Path(tmp)/"workspace",args.profile),indent=2),flush=True)

if __name__=="__main__":main()
