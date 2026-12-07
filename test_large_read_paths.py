"""Exact selection and pagination parity for the large-index read paths."""
from contextlib import closing
import sqlite3,unittest
from unittest.mock import patch
from test_issue_overview_scale import IssueOverviewTests
from workspace_app import findings_store as f

class ReadPathTests(unittest.TestCase):
    # Reuse the real isolated analysis fixture without inheriting unrelated tests.
    setUp=IssueOverviewTests.setUp

    def exact(self,fn,**kwargs):
        with patch.object(f,"_has_read_index",return_value=False):
            return fn(self.ws,self.a["id"],**kwargs)

    def test_covering_search_parity_all_filters_and_cursors(self):
        initial=f.results(self.ws,self.a["id"],status="FAIL",limit=20)["items"]
        self.assertGreaterEqual(len(initial),4)
        f.decision(self.ws,self.a["id"],initial[0]["id"],"accepted","Fixture reason")
        f.decision(self.ws,self.a["id"],initial[1]["id"],"in_progress","Fixture reason")
        f.decision(self.ws,self.a["id"],initial[2]["id"],"excluded","Fixture reason")
        with self.ws.write() as db:
            db.execute("UPDATE finding_workflow SET rule_version=rule_version+1 WHERE finding_id=?",(initial[2]["id"],))
        for opt in (
            {"status":"FAIL","query":"FIXTURE.TEST"},
            {"status":"all","query":"fixture.test"},
            {"status":"UNKNOWN","query":"fixture.test"},
            {"status":"FAIL","query":initial[0]["url"].upper()},
            {"status":"FAIL","query":"no-match-Z947"},
            {"status":"FAIL","query":"fixture","rule_id":initial[0]["rule_id"]},
            {"status":"FAIL","query":"fixture","severity":initial[0]["severity"]},
            {"status":"FAIL","query":"fixture","group_id":initial[0]["group_id"]},
            {"status":"FAIL","query":"fixture","category":"links"},
            *({"status":"FAIL","query":"fixture","workflow_state":s} for s in f.WORKFLOW_STATES)):
            with self.subTest(opt=opt):
                after=""
                for _ in range(3):
                    args=opt|{"limit":2,"after_id":after}
                    expected=self.exact(f.results,**args)
                    with patch.object(f,"_legacy_result_rows",side_effect=AssertionError("covering path not used")):
                        actual=f.results(self.ws,self.a["id"],**args)
                    self.assertEqual(actual,expected)
                    if not actual["has_more"]:break
                    after=actual["next_after_id"]

    def test_groups_all_pages_and_filtered_fallback(self):
        after="";seen=[]
        for _ in range(100):
            args={"limit":2,"after_id":after}
            actual=f.groups(self.ws,self.a["id"],**args)
            self.assertEqual(actual,self.exact(f.groups,**args))
            seen.extend(r["group_id"] for r in actual["items"])
            if not actual["has_more"]:break
            after=actual["next_after_id"]
        else:self.fail("group paging did not terminate")
        self.assertEqual(len(seen),len(set(seen)))
        for opt in ({"category":"links"},{"rule_id":"link.target"}):
            self.assertEqual(f.groups(self.ws,self.a["id"],**opt),self.exact(f.groups,**opt))

    def test_missing_old_index_preserved_and_legacy_query(self):
        expected=f.results(self.ws,self.a["id"],query="fixture",limit=3)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP INDEX result_search_cover");db.commit()
        from workspace_app.catalog import sha256
        before=sha256(self.path)
        with patch.object(f,"_covered_result_rows",side_effect=AssertionError("legacy index must not use covering path")):
            self.assertEqual(f.results(self.ws,self.a["id"],query="fixture",limit=3),expected)
        self.assertEqual(sha256(self.path),before)
        # Group path remains available on the unchanged older index.
        self.assertEqual(f.groups(self.ws,self.a["id"],limit=2),self.exact(f.groups,limit=2))

if __name__=="__main__":unittest.main()

