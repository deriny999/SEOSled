"""Bounded graph studio never infers links outside the stored sample."""
import sqlite3
import unittest
from unittest.mock import patch
from workspace_app.graph_studio import graph_studio

class GraphStudioTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,http_status INTEGER);
        CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER,PRIMARY KEY(source_id,position));""")
        self.db.executemany("INSERT INTO task VALUES(?,?,?,?)",[
            (1,"page","https://fixture.test/",200),
            (2,"page","https://fixture.test/catalog/a",200),
            (3,"page","https://fixture.test/catalog/b",404),
            (4,"asset","https://fixture.test/file.css",200),
            (5,"page","https://fixture.test/news/x",None)])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
            (1,0,"link","https://fixture.test/catalog/a",1),
            (1,1,"link","https://fixture.test/catalog/a",1),
            (2,0,"link","https://fixture.test/catalog/b",1),
            (3,0,"link","https://fixture.test/missing",1),
            (3,1,"link","https://outside.test/",0),
            (4,0,"link","https://fixture.test/",1),
            (2,1,"canonical","https://fixture.test/",1)])
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")

    def test_observed_counts_and_unavailable_targets(self):
        result=graph_studio(self.db)
        self.assertEqual(result["total_saved_pages"],4)
        self.assertEqual(result["sampled_pages"],4)
        self.assertEqual(result["sampled_occurrences"],4)
        self.assertEqual(result["outside_sample_occurrences"],1)
        self.assertEqual({c["label"]:c["pages"] for c in result["clusters"]},{"/":1,"/catalog":2,"/news":1})
        self.assertEqual({(e["source"],e["target"]):e["occurrences"] for e in result["links"]},{("path:/","path:/catalog"):2,("path:/catalog","path:/catalog"):1})
        self.assertEqual(next(c for c in result["clusters"] if c["label"]=="/news")["http"],{"none":1})
        self.assertEqual(graph_studio(self.db,relation="canonical")["sampled_occurrences"],1)
        self.assertEqual(len(graph_studio(self.db,depth=2)["clusters"]),4)

    def test_sample_and_cluster_bounds_and_edge_cap(self):
        self.db.execute("PRAGMA query_only=OFF")
        self.db.executemany("INSERT INTO task VALUES(?,?,?,?)",[(i,"page",f"https://fixture.test/segment-{i}",200) for i in range(6,306)])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[(1,i,"link","https://fixture.test/catalog/a",1) for i in range(2,10010)])
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        r=graph_studio(self.db,limit=250)
        self.assertEqual(r["sampled_pages"],250)
        self.assertTrue(r["pages_truncated"])
        self.assertTrue(r["clusters_truncated"])
        self.assertLessEqual(len(r["clusters"]),19)
        self.assertEqual(sum(c["pages"] for c in r["clusters"]),250)
        self.assertTrue(r["edges_truncated"])
        self.assertEqual(r["sampled_occurrences"],10000)

    def test_expanded_graph_streams_counts_and_caps(self):
        self.db.execute("PRAGMA query_only=OFF")
        self.db.executemany("INSERT INTO task VALUES(?,?,?,?)",[(i,"page",f"https://fixture.test/catalog/{i}",200) for i in range(6,12006)])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[(i,j,"link","https://fixture.test/catalog/a",1) for i in range(6,12006) for j in range(5)])
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        r=graph_studio(self.db,limit=10000)
        self.assertEqual(r["total_saved_pages"],12004)
        self.assertEqual(r["sampled_pages"],10000)
        self.assertTrue(r["pages_truncated"])
        self.assertEqual(r["edge_limit"],50000)
        self.assertEqual(r["sampled_occurrences"],49984)
        self.assertFalse(r["edges_truncated"])
        self.assertEqual(sum(x["occurrences"] for x in r["links"])+r["outside_sample_occurrences"],r["sampled_occurrences"])
        r=graph_studio(self.db,limit=50000)
        self.assertEqual(r["sampled_pages"],12004)
        self.assertFalse(r["pages_truncated"])
        self.assertEqual(r["sampled_occurrences"],60004)
        self.assertEqual(sum(x["pages"] for x in r["clusters"]),12004)
        self.assertFalse(r["page_byte_limit_reached"])
        with patch("workspace_app.graph_studio.ADDRESS_BUDGET",300):
            capped=graph_studio(self.db,limit=10000)
        self.assertTrue(capped["page_byte_limit_reached"])
        self.assertTrue(capped["pages_truncated"])
        self.assertLess(capped["sampled_pages"],10000)
        self.assertEqual(sum(x["occurrences"] for x in capped["links"])+capped["outside_sample_occurrences"],capped["sampled_occurrences"])

    def test_missing_index_and_invalid_parameters(self):
        self.db.execute("PRAGMA query_only=OFF")
        self.db.execute("DROP TABLE edge")
        self.db.execute("PRAGMA query_only=ON")
        self.assertFalse(graph_studio(self.db)["edge_index_available"])
        for kw in ({"limit":2500},{"depth":3},{"relation":"invalid"}):
            with self.assertRaises(ValueError):graph_studio(self.db,**kw)

if __name__=="__main__":
    unittest.main()
