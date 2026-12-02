"""Offline evidence contracts for the full-catalogue experiment."""
import json
import sqlite3
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from experiments.graph_sql_budget_review import aggregate_bounded
from experiments.graph_full_aggregation_review import selected,stream_exact
from experiments.woocommerce_product_evidence_review import nodes,types
from experiments.shared_html_events_review import CASES,ordinary,shared
from crawler import Response
from experiments.woocommerce_catalogue_acceptance import (
    BASE, ROBOTS, PINNED, receipt_key, write_capture, load_capture,
)

URL=BASE+"/product/lab-product-0001/"

class CatalogueAcceptanceTests(unittest.TestCase):
    def test_exact_product_and_robots_receipt_identity(self):
        self.assertEqual(receipt_key(URL),"lab-product-0001")
        self.assertEqual(receipt_key(ROBOTS),"robots")
        for value in (URL+"?add-to-cart=1",URL+"#a",BASE+"/checkout/",
                      BASE+"/product/lab-product-1051/","https://elsewhere.test/"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):receipt_key(value)

    def test_sealed_capture_roundtrip_and_mutation_rejection(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            self.assertIsNone(load_capture(folder,URL))
            r=Response(200,b"<title>Fixture</title>",{"content-type":"text/html; charset=utf-8"})
            write_capture(folder,URL,r,PINNED[0][0])
            actual,meta=load_capture(folder,URL)
            self.assertEqual(actual.body,r.body)
            self.assertEqual(meta["source"],PINNED[0][0])
            with self.assertRaises(ValueError):write_capture(folder,URL,r,"actual_local_http")
            (folder/"lab-product-0001.body").write_bytes(b"changed")
            with self.assertRaises(ValueError):load_capture(folder,URL)

    def test_incomplete_capture_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            (folder/"lab-product-0001.body").write_bytes(b"orphan")
            with self.assertRaises(ValueError):load_capture(folder,URL)

    def test_capture_rejects_non_html_or_failed_product(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for response in (Response(404,b"missing"),Response(200,b"json",{"content-type":"application/json"}),
                             Response(None,error="test_failure")):
                with self.subTest(response=response):
                    with self.assertRaises(ValueError):write_capture(folder,URL,response,"actual_local_http")
            self.assertEqual(list(folder.iterdir()),[])

    def test_unknown_provenance_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            write_capture(folder,URL,Response(200,b"<p>x</p>",{"content-type":"text/html"}),"actual_local_http")
            p=folder/"lab-product-0001.json"
            row=json.loads(p.read_bytes());row["source"]="unverified"
            p.write_text(json.dumps(row),encoding="utf-8")
            with self.assertRaises(ValueError):load_capture(folder,URL)

class ExactGraphBudgetTests(unittest.TestCase):
    def fixture(self):
        db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        db.executescript("""
          CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,http_status INTEGER);
          CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER);
        """)
        db.executemany("INSERT INTO task VALUES(?,?,?,?)",[
            (1,"page",BASE+"/a/x/",200),(2,"robots",ROBOTS,200),(3,"page",BASE+"/b/y/",200)])
        db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
            (1,0,"link",BASE+"/b/y/",1),(1,1,"link",BASE+"/b/y/",1),
            (1,2,"link",BASE+"/unknown/",1),(3,0,"link",BASE+"/a/x/",1),
            (3,1,"link","https://external.test/",0),(3,2,"canonical",BASE+"/a/x/",1)])
        db.commit()
        return db

    def test_exact_duplicates_and_outside_sample(self):
        db=self.fixture()
        try:
            db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
            rows=selected(db,250,1)
            result,details=aggregate_bounded(db,rows,edge_cap=4)
            self.assertEqual(result,(4,1,Counter({("path:/a","path:/b"):2,("path:/b","path:/a"):1})))
            self.assertEqual(result,stream_exact(db,rows,edge_cap=4))
            self.assertEqual(details["sql_group_rows"],3)
            with self.assertRaisesRegex(ValueError,"edge budget exceeded"):
                aggregate_bounded(db,rows,edge_cap=3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM edge").fetchone()[0],6)
        finally:db.close()

    def test_aggregate_requires_pinned_readonly_transaction(self):
        db=self.fixture()
        try:
            rows=selected(db,250,1)
            with self.assertRaisesRegex(ValueError,"pinned read-only"):
                aggregate_bounded(db,rows)
            db.execute("PRAGMA query_only=ON")
            with self.assertRaisesRegex(ValueError,"pinned read-only"):
                aggregate_bounded(db,rows)
        finally:db.close()

    def test_jsonld_independent_node_walk(self):
        value={"@graph":[{"@type":["Product","Thing"],"offers":{"@type":"Offer"}},
                         {"@type":"Organization","child":[{"@type":None}]}]}
        found={t for node in nodes(value) for t in types(node)}
        self.assertEqual(found,{"Product","Thing","Offer","Organization"})

class SharedEventFeasibilityTests(unittest.TestCase):
    def test_existing_extractors_preserve_full_component_evidence(self):
        for i,(html,syntax,encoding) in enumerate(CASES):
            with self.subTest(case=i):
                self.assertEqual(ordinary(html,"https://fixture.test/",syntax,encoding),
                                 shared(html,"https://fixture.test/",syntax,encoding))

if __name__=="__main__":unittest.main()
