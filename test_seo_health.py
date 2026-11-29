"""Health counts must not invent successful observations or conflate units."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest

from findings import STATES
from workspace_app.seo_health import project_health,http_from_page_index,page_metrics_from_index,rule_matrix,HTTP_BUCKETS,DEPTH_BUCKETS


def fixture():
    def row(**values):
        return {**dict.fromkeys(STATES,0),**values}
    by_rule={"http.page":row(PASS=2,FAIL=1,UNKNOWN=1),
             "render.incomplete":row(PASS=1,FAIL=1,NOT_APPLICABLE=2),
             "dup.similar":row(NOT_RUN=4)}
    findings={"counts":{s:sum(r[s] for r in by_rule.values()) for s in STATES},
              "by_rule":by_rule,"severity":{"high":1,"medium":1,"low":0,"info":0},
              "affected_urls":1,"groups":2}
    a={"id":"a","summary":{"pages":4,"indexability":{"eligible":1,"unknown":2,"ineligible":1},
                           "findings":findings,"modules":{"seo":"calculated","similarity":"not_run"},
                           "coverage":{"status":"limited","scope_mode":"list","observed_html_sources_count":1,
                                       "sitemap_gaps_count":0,"limit_reasons":["javascript_rendering_incomplete"]}}}
    r={"id":"r","coverage":{"rendering":"isolated_javascript","html_pages":3,
                           "rendering_counts":{"complete":1,"partial":1}}}
    h={**dict.fromkeys(HTTP_BUCKETS,0),"2xx":2,"4xx":1,"none":1}
    return a,r,h


class HealthTests(unittest.TestCase):
    def test_projection_separate_populations_and_conservative_coverage(self):
        a,r,h=fixture()
        before=deepcopy((a,r,h))
        result=project_health(a,r,h)
        self.assertEqual(result["pages"],4)
        self.assertEqual(sum(result["http"].values()),4)
        self.assertEqual(sum(result["indexability"].values()),4)
        self.assertEqual(sum(result["rule_counts"].values()),12)
        self.assertEqual(result["affected_urls"],1)
        self.assertEqual(result["coverage"]["scope"],"list")
        self.assertEqual(result["coverage"]["status"],"limited")
        self.assertEqual(result["coverage"]["render_counts"],{"complete":1,"partial":1,"fallback":0,"unrecorded":1})
        self.assertEqual(result["coverage"]["observed_html_sources"],1)
        self.assertEqual(result["rule_categories"]["duplicates"]["counts"]["NOT_RUN"],4)
        self.assertEqual(result["rule_categories"]["http"]["counts"]["UNKNOWN"],1)
        self.assertEqual((a,r,h),before)

    def test_missing_or_inconsistent_counts_not_zero_success(self):
        a,r,h=fixture()
        a["summary"]["indexability"]={"eligible":3}
        a["summary"]["findings"]["by_rule"]["http.page"]["PASS"]=9
        r["coverage"]["rendering_counts"]={"complete":5}
        h["2xx"]=8
        result=project_health(a,r,h)
        self.assertIsNone(result["http"])
        self.assertIsNone(result["indexability"])
        self.assertIsNone(result["rule_categories"])
        self.assertIsNone(result["coverage"]["render_counts"])
        self.assertIsNone(rule_matrix(None))
        a["summary"]={"pages":4}
        r={"id":"r","imported":True,"coverage":{"rendering":"static_html"}}
        result=project_health(a,r,None)
        self.assertIsNone(result["rule_counts"])
        self.assertIsNone(result["affected_urls"])
        self.assertEqual(result["coverage"]["status"],"unknown")
        self.assertEqual(result["coverage"]["scope"],"unknown")
        self.assertEqual(result["coverage"]["rendering"],"unknown")

    def test_depth_scope_and_total_guard(self):
        a,r,h=fixture()
        d={**dict.fromkeys(DEPTH_BUCKETS,0),"0":1,"1":1,"4plus":1,"unknown":1}
        self.assertIsNone(project_health(a,r,h,d)["depth"])
        a["summary"]["coverage"]["scope_mode"]="spider"
        self.assertEqual(project_health(a,r,h,d)["depth"],d)
        d["0"]=9
        self.assertIsNone(project_health(a,r,h,d)["depth"])

    def test_http_projection_only_selected_analysis_and_final_codes(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"index.sqlite"
            self.assertIsNone(http_from_page_index(path,"a"))
            self.assertFalse(path.exists())
            db=sqlite3.connect(path)
            db.execute("CREATE TABLE page_result(analysis_id TEXT,url TEXT,payload TEXT,PRIMARY KEY(analysis_id,url))")
            values=[200,301,404,503,None,0,True,"200",103]
            depths=[0,1,2,3,4,12,True,-1,None]
            db.executemany("INSERT INTO page_result VALUES(?,?,?)",
                           [("a",str(i),json.dumps({"site":{"http_status":value,"depth":depths[i]}})) for i,value in enumerate(values)]
                           +[("b","0",json.dumps({"site":{"http_status":200}})),("a","bad","invalid-json")])
            db.commit();db.close()
            original=path.read_bytes()
            self.assertEqual(http_from_page_index(path,"a"),
                             {"1xx":1,"2xx":1,"3xx":1,"4xx":1,"5xx":1,"none":5})
            self.assertEqual(page_metrics_from_index(path,"a")["depth"],
                             {"0":1,"1":1,"2":1,"3":1,"4plus":2,"unknown":4})
            self.assertEqual(path.read_bytes(),original)
            self.assertEqual(http_from_page_index(path,"b")["2xx"],1)


if __name__=="__main__":unittest.main()
