"""Issue overview preserves exact workflow counts with a sparse overlay."""
import json,sqlite3,tempfile,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from workspace_app import findings_store as f
from workspace_app.catalog import Workspace
from workspace_app.worker import process_one
from test_workspace import factory,SEED,OPTIONS

class IssueOverviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws=Workspace(Path(self.tmp.name)/"data")
        p=self.ws.create_project("Overview fixture")
        self.site=self.ws.create_site(p["id"],"Site",SEED,OPTIONS)
        run=self.ws.create_run(self.site["id"])
        for _ in range(5):
            if not process_one(self.ws,fetch_factory=factory()):break
        self.run=self.ws.run_detail(run["id"])
        self.a=next(a for a in self.run["analyses"] if a["state"]=="ready")
        self.a=self.ws.get("analysis",self.a["id"])
        self.path=self.ws.analysis_dir(self.a)/"findings.sqlite"
    def exact(self):
        with patch.object(f,"_overview_saved_severity",return_value=None):
            return f.issue_overview(self.ws,self.a["id"])
    def test_fast_path_matches_legacy_with_real_workflow(self):
        base=self.exact()
        with patch.object(f,"_overview_rows",side_effect=AssertionError("full scan")):
            self.assertEqual(f.issue_overview(self.ws,self.a["id"]),base)
        failures=f.results(self.ws,self.a["id"],status="FAIL",limit=10)["items"]
        self.assertGreaterEqual(len(failures),4)
        for row,state in zip(failures[:4],("accepted","excluded","in_progress","open")):
            f.decision(self.ws,self.a["id"],row["id"],state,"Fixture reason")
        # Stale rule version must not subtract a currently open finding.
        with self.ws.write() as db:
            db.execute("UPDATE finding_workflow SET rule_version=rule_version+1 WHERE finding_id=?",(failures[0]["id"],))
        expected=self.exact()
        with patch.object(f,"_overview_rows",side_effect=AssertionError("full scan")):
            actual=f.issue_overview(self.ws,self.a["id"])
        self.assertEqual(actual,expected)
        self.assertEqual(actual["counts"]["accepted"],0)
        self.assertEqual(actual["counts"]["excluded"],1)
        self.assertEqual(actual["counts"]["in_progress"],1)
        self.assertEqual(actual["total_fail"],base["total_fail"])
    def test_inconsistent_catalog_summary_uses_exact_fallback(self):
        expected=self.exact()
        a=self.a["summary"];a["findings"]["severity"]["high"]+=1
        with self.ws.write() as db:
            db.execute("UPDATE analysis SET summary=? WHERE id=?",(json.dumps(a),self.a["id"]))
        with patch.object(f,"_overview_rows",wraps=f._overview_rows) as fallback:
            actual=f.issue_overview(self.ws,self.a["id"])
        self.assertEqual(actual,expected)
        self.assertEqual(fallback.call_count,1)
    def test_missing_aggregate_uses_exact_fallback(self):
        expected=self.exact()
        # Derived synthetic index only; exercise compatibility with old metadata.
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DELETE FROM meta WHERE key='summary'")
            db.commit()
        with patch.object(f,"_overview_rows",wraps=f._overview_rows) as fallback:
            self.assertEqual(f.issue_overview(self.ws,self.a["id"]),expected)
        self.assertEqual(fallback.call_count,1)

if __name__=="__main__":unittest.main()

