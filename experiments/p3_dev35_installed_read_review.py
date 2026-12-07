"""Verify exact current package equivalence and installed large reads.
The earlier archive passed complete Windows native upgrade/restore gates.
The new commit changes only CI/research files; compare every packaged member
before reusing that evidence. Run installed application against same frozen
index and compare previously independently verified response digests.
"""
from pathlib import Path
import argparse,sys,json,zipfile,hashlib
from contextlib import closing
from unittest.mock import patch
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main(root,install,archive,head,out):
    assert not out.exists()
    sys.path.insert(0,str(install/"app"))
    from install_release import verify
    from workspace_app.catalog import Workspace
    from workspace_app import findings_store as f
    from crawler_cli import VERSION
    from release_version import RELEASE_VERSION
    from experiments.p3_graph_explorer_review import identity,times,sig,readonly
    from experiments.p3_analytics_read_review import AID
    assert (RELEASE_VERSION,VERSION)==("0.6.0-dev.35","0.6.0-dev.29")
    old=verify(install/"app")
    assert old["commit"]=="01f433ba843a6a6c2e0d4d7e92aeba7f1139ac9c"
    oldzip=install.parent/"SEOSled-0.6.0-dev.35.zip"
    assert sha(oldzip)=="158aebea970b9a08315f63869b770e4903f8f31dc8a05d52352d89c2419ecdb9"
    with zipfile.ZipFile(archive) as z:
        m=json.loads(z.read("release-manifest.json"))
        assert m["commit"]==head and m["version"]==RELEASE_VERSION and m["engine_version"]==VERSION
        assert m["files"]==old["files"],"packaged content differs; repeat native acceptance required"
        assert sorted(z.namelist())==sorted([q["path"] for q in m["files"]]+["release-manifest.json"])
        for v in m["files"]:
            raw=z.read(v["path"])
            assert len(raw)==v["size"] and hashlib.sha256(raw).hexdigest()==v["sha256"]
    print(json.dumps({"package_files_equivalent":len(m["files"]),"new_archive_sha256":sha(archive),"head":head}),flush=True)
    o=root/"p3-performance-dev33-20261207"
    prior=json.loads((o/"dev35-large-read-native.json").read_bytes())
    assert prior["accepted"] and sha(o/"dev35-large-read-native.json")=="3c093692c0518c3a4fdecb53e847e857a711a8802fc7bc7bb69f4eeb234a0ebb"
    class RO(Workspace):
        def __init__(self,p):self.root=p.resolve();self.catalog=self.root/"workspace.sqlite"
        def connect(self,readonly=False):
            assert readonly,"writes prohibited"
            return super().connect(True)
    ws=RO(root/"acceptance-1.0-scale-100k/analysis/workspace")
    a=ws.get("analysis",AID);original=ws.analysis_dir(a)/"findings.sqlite";copy=o/"search-group-prototype.sqlite"
    def source():return {"original":identity(original),"copy":identity(copy),"catalog":identity(ws.catalog)}
    before=source();assert before==prior["source"]
    with readonly(copy) as db:
        example=db.execute("SELECT url FROM result WHERE status='FAIL' ORDER BY id LIMIT 1").fetchone()[0]
    expected={r["case"]:r for r in prior["records"]}
    results=[]
    def measure(name,fn):
        v,t=times(fn,3)
        assert sig(v)==expected[name]["sha256"] and len(v["items"])==expected[name]["items"] and v["has_more"]==expected[name]["has_more"],name
        row={"case":name,"sha256":sig(v),"median_s":t["median_s"],"max_s":t["max_s"],"items":len(v["items"])}
        results.append(row);print(json.dumps(row),flush=True);return v
    assert Path(f.__file__).resolve().parent.parent==install/"app"
    with patch.object(f,"index_path",return_value=(a,copy)),patch.object(f,"_legacy_result_rows",side_effect=AssertionError("covering path required")):
        for status in ("FAIL","all"):
            tag=status.lower()
            for name,q in (("url",example.upper()),("broad","fixture.test"),("absent","NoMatchingFixtureZ947")):
                key=tag+"_"+name
                v=measure(key,lambda status=status,q=q:f.results(ws,AID,status=status,query=q,limit=100))
                if v["has_more"]:
                    measure(key+"_next",lambda status=status,q=q,v=v:f.results(ws,AID,status=status,query=q,limit=100,after_id=v["next_after_id"]))
    g=measure("legacy_original_groups",lambda:f.groups(ws,AID,limit=100))
    measure("legacy_original_groups_next",lambda:f.groups(ws,AID,limit=100,after_id=g["next_after_id"]))
    assert len(results)==len(expected)==10
    assert source()==before
    # Actual fresh installed platform acceptance and restored workspace:
    # new covering index exists on each analysis, including after restore.
    work=install.parent/"windows-platform"
    fresh=RO(work/"fresh-workspace");restored=RO(work/"restored")
    with fresh.read() as db:
        aids=[r[0] for r in db.execute("SELECT id FROM analysis WHERE state='ready' ORDER BY id")]
    assert len(aids)==2
    for aid in aids:
        for w in (fresh,restored):
            path=w.analysis_dir(w.get("analysis",aid))/"findings.sqlite"
            with f.open_index(path) as db:
                assert f._has_read_index(db,"result_search_cover",f._SEARCH_INDEX_COLUMNS)
                assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        assert f.issue_overview(fresh,aid)==f.issue_overview(restored,aid)
    v={"app":RELEASE_VERSION,"engine":VERSION,"installed_commit":old["commit"],"equivalent_head":head,
        "archive_sha256":sha(archive),"packaged_files":len(m["files"]),"exact_member_hashes_match":True,
        "source_unchanged":True,"large_reads":results,"fresh_restored_index_checks":4,
        "previous_reference_sha256":sha(o/"dev35-large-read-native.json"),"origin_requests":0,"accepted":True}
    with out.open("x",encoding="utf-8") as f:json.dump(v,f,indent=2)
    print(json.dumps({"accepted":True,"cases":len(results),"receipt":sha(out)}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--install",type=Path,required=True);p.add_argument("--archive",type=Path,required=True);p.add_argument("--head",required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();main(a.root.resolve(),a.install.resolve(),a.archive.resolve(),a.head,a.output.resolve())

