"""Comparison Studio keeps evidence, coverage and historical indexes distinct."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from workspace_app.compare_studio import comparison_metrics,url_page
from workspace_app.findings_store import build_delta_index,delta_page
from workspace_app.catalog import Workspace,sha256
from workspace_app.worker import process_one
from test_workspace import SEED,OPTIONS,factory


def fixture():
    old={"id":"a","rule_id":"link.target","rule_version":1,"url":SEED+"source",
         "target":SEED+"missing","status":"FAIL","severity":"high","confidence":"observed",
         "evidence":{"http_status":404}}
    new={**old,"status":"PASS","evidence":{"http_status":200}}
    other={**old,"id":"b","rule_id":"meta.title.missing","url":SEED+"item","target":None}
    result={"pages":{"before_count":5,"after_count":6,"shared_count":4,
         "observed_before_count":4,"observed_after_count":4,"shared_observed_count":3,
         "changes":[{"url":SEED+"missing","fields":{"http_status":{"before":404,"after":200},
                    "title":{"before":"","after":"Recovered"},"location":{"before":None,"after":"/new"}}}],
         "unavailable":[{"url":SEED+"missing","fields":{"h1":{"before":"unobserved","after":"observed"}}}],
         "first_observed":[SEED+"new"],"not_observed_after":[SEED+"old"],
         "only_before":[SEED+"old"],"only_after":[SEED+"new",SEED+"queued"],
         "unobserved_both":[SEED+"queued"]},
        "graph":{"before_observed_html_sources_count":3,"after_observed_html_sources_count":4,
                 "shared_observed_html_sources_count":2,
                 "source_changes":[{"url":SEED+"source","targets":[{"url":SEED+f"t/{i}",
                        "before_occurrences":1,"after_occurrences":2} for i in range(25)]}],
                 "target_changes":[{"url":SEED+"missing","before":{"occurrences":1,"sources":[{"url":SEED+"source","occurrences":1}]},
                       "after":{"occurrences":0,"sources":[]}}]},
        "findings":{"items":[{"id":"a","status":"resolved","reason":"reobserved_pass","before":old,"after":new},
                             {"id":"b","status":"new","reason":"first_detected","before":None,"after":other}]}}
    return result


class LocalIndex:
    """Minimal workspace protocol for pure index tests."""
    def __init__(self,path):self.path=path
    def get(self,table,id):return {"state":"ready"}
    def comparison_path(self,comparison):return self.path


class CompareStudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"comparison.json"
        self.ws=LocalIndex(self.path)
        self.result=fixture()

    def build(self,legacy=False):
        build_delta_index(self.path.with_suffix(".sqlite"),self.result["findings"],{"fixture":1},
                          result=None if legacy else self.result)

    def test_metrics_keep_populations_and_categories_separate(self):
        m=comparison_metrics(self.result)
        self.assertEqual(m["population"]["shared_observed_count"],3)
        self.assertEqual(m["url_views"]["only_after"],2)
        self.assertEqual(m["url_views"]["first_observed"],1)
        self.assertEqual(m["findings_by_category"]["links"]["resolved"],1)
        self.assertEqual(m["findings_by_category"]["metadata"]["new"],1)
        self.assertEqual(m["graph_population"]["shared_observed_html_sources_count"],2)

    def test_url_views_preserve_before_after_and_bounded_graph_samples(self):
        self.build()
        path=self.path.with_suffix(".sqlite");original=path.read_bytes()
        changed=url_page(self.ws,"fixture",view="changed")["items"][0]
        self.assertEqual(changed["fields"]["http_status"],{"before":404,"after":200})
        self.assertEqual(changed["fields"]["title"]["before"],"")
        self.assertIsNone(changed["fields"]["location"]["before"])
        unavailable=url_page(self.ws,"fixture",view="unavailable")["items"][0]
        self.assertEqual(unavailable["url"],changed["url"])
        self.assertEqual(unavailable["fields"]["h1"]["before"],"unobserved")
        source=url_page(self.ws,"fixture",view="graph_sources")["items"][0]
        self.assertEqual(len(source["targets"]),20)
        self.assertTrue(source["targets_truncated"])
        self.assertEqual(source["changed_targets"],25)
        self.assertEqual(source["after_changed_occurrences"],50)
        target=url_page(self.ws,"fixture",view="graph_targets")["items"][0]
        self.assertEqual(target["after"]["occurrences"],0)
        first=url_page(self.ws,"fixture",view="only_after",limit=1)
        self.assertTrue(first["has_more"])
        second=url_page(self.ws,"fixture",view="only_after",after_url=first["next_after_url"],limit=1)
        self.assertNotEqual(first["items"][0]["url"],second["items"][0]["url"])
        self.assertFalse(second["has_more"])
        self.assertEqual(url_page(self.ws,"fixture",view="only_after",query="QUEUED")["items"],[{"url":SEED+"queued"}])
        self.assertEqual(path.read_bytes(),original)

    def test_finding_filters_and_legacy_read_only(self):
        self.build(legacy=True)
        path=self.path.with_suffix(".sqlite");original=path.read_bytes()
        page=delta_page(self.ws,"fixture",status="resolved",category="links",severity="high",query="missing")
        self.assertEqual([r["id"] for r in page["items"]],["a"])
        self.assertEqual(page["items"][0]["before"]["evidence"]["http_status"],404)
        self.assertEqual(page["items"][0]["after"]["evidence"]["http_status"],200)
        self.assertFalse(delta_page(self.ws,"fixture",status="new",category="links")["items"])
        self.assertEqual(delta_page(self.ws,"fixture",rule_id="meta.title.missing")["items"][0]["id"],"b")
        self.assertEqual(delta_page(self.ws,"fixture",query="' OR 1=1 --")["items"],[])
        self.assertFalse(url_page(self.ws,"fixture")["available"])
        # No hidden migration on a historical ready comparison.
        build_delta_index(path,self.result["findings"],{"fixture":1},result=self.result)
        self.assertEqual(path.read_bytes(),original)
        for kwargs in ({"category":"bad"},{"rule_id":"bad"},{"severity":"bad"},{"limit":501}):
            with self.assertRaises(ValueError):delta_page(self.ws,"fixture",**kwargs)
        with self.assertRaises(ValueError):url_page(self.ws,"fixture",view="bad")
        with self.assertRaises(ValueError):url_page(self.ws,"fixture",limit=201)

    def test_new_comparison_publication_and_snapshot_immutability(self):
        ws=Workspace(Path(self.tmp.name)/"data")
        p=ws.create_project("Fixture")
        site=ws.create_site(p["id"],"Fixture",SEED,OPTIONS)
        runs=[]
        for variant in (0,1):
            r=ws.create_run(site["id"])
            while process_one(ws,fetch_factory=factory(variant)):pass
            runs.append(ws.get("run",r["id"]))
        originals=[sha256(ws.snapshot(r)) for r in runs]
        comparison=ws.queue_comparison(runs[0]["id"],runs[1]["id"])
        while process_one(ws,fetch_factory=factory(1)):pass
        c=ws.get("comparison",comparison["id"])
        self.assertEqual(c["state"],"ready",c.get("error"))
        self.assertEqual(c["summary"]["studio"]["version"],1)
        items=url_page(ws,c["id"],view="changed")["items"]
        missing=next(r for r in items if r["url"]==SEED+"missing")
        self.assertEqual(missing["fields"]["http_status"],{"before":404,"after":200})
        resolved=delta_page(ws,c["id"],status="resolved",category="links",query="missing")
        self.assertEqual(len(resolved["items"]),1)
        self.assertEqual([sha256(ws.snapshot(r)) for r in runs],originals)
        self.assertEqual(c["summary"]["studio"]["url_views"]["changed"],len(items))
        # Optional UI/API dependencies are installed in the browser suite.
        import importlib.util
        if importlib.util.find_spec("fastapi") is not None:
            from fastapi.testclient import TestClient
            from workspace_app.api import create_app
            app=create_app(ws,"fixture-token",8765,start_scheduler=False)
            auth={"Authorization":"Bearer fixture-token"}
            path="/api/comparisons/"+c["id"]
            with TestClient(app,base_url="http://127.0.0.1:8765") as client:
                self.assertEqual(client.get(path+"/urls").status_code,401)
                self.assertEqual(client.get(path+"/urls?view=bad",headers=auth).status_code,400)
                response=client.get(path+"/urls?view=changed&query=missing",headers=auth)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json()["items"][0]["fields"]["http_status"],{"before":404,"after":200})
                response=client.get(path+"/findings?status=resolved&category=links&query=missing",headers=auth)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(len(response.json()["items"]),1)



if __name__=="__main__":unittest.main()
