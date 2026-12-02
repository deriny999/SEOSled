"""Exact Graph Studio aggregation and resource-bound contracts."""
from collections import Counter
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace_app.graph_studio import graph_studio, _FULL_SLOT


class GraphAggregateTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,http_status INTEGER,UNIQUE(kind,url));
        CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER,PRIMARY KEY(source_id,position));
        """)
        self.db.executemany("INSERT INTO task VALUES(?,?,?,?)",[
            (1,"page","https://fixture.test/",200),
            (2,"page","https://fixture.test/catalog/a",200),
            (3,"page","https://fixture.test/catalog/b",404),
            (4,"asset","https://fixture.test/asset.css",200),
            (5,"page","https://fixture.test/news/x",None),
        ])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
            (1,0,"link","https://fixture.test/catalog/a",1),
            (1,1,"link","https://fixture.test/catalog/a",1),
            (2,0,"link","https://fixture.test/catalog/b",1),
            (3,0,"link","https://fixture.test/missing",1),
            (3,1,"link","https://outside.test/",0),
            (4,0,"link","https://fixture.test/",1),
            (2,1,"canonical","https://fixture.test/",1),
            (3,2,"redirect","https://fixture.test/news/x",1),
            (5,0,"static_link","https://fixture.test/catalog/a",1),
            (5,1,"static_link","https://fixture.test/asset.css",1),
        ])
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        self.db.execute("BEGIN")

    def writable(self):
        self.db.rollback()
        self.db.execute("PRAGMA query_only=OFF")

    def pin(self):
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        self.db.execute("BEGIN")

    def test_exact_parity_when_prefix_not_truncated(self):
        for relation,n in (("link",4),("canonical",1),("redirect",1),("static_link",2)):
            for depth in (1,2):
                with self.subTest(relation=relation,depth=depth):
                    sample=graph_studio(self.db,depth=depth,relation=relation)
                    full=graph_studio(self.db,depth=depth,relation=relation,aggregation="full")
                    self.assertEqual(full["sampled_occurrences"],n)
                    self.assertEqual(full["edge_limit"],1_000_000)
                    self.assertFalse(full["edges_truncated"])
                    self.assertEqual(full["aggregation"],"full")
                    for key in sample.keys()-{"coverage","aggregation","edge_limit"}:
                        self.assertEqual(sample[key],full[key],key)

    def test_dense_graph_full_vs_prefix_and_page_boundary(self):
        self.writable()
        self.db.executemany("INSERT INTO task VALUES(?,?,?,?)",[
            (i,"page",f"https://fixture.test/section/{i}",200) for i in range(6,306)])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
            (1,i,"link","https://fixture.test/catalog/a",1) for i in range(2,10004)])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
            (2,9,"link","https://fixture.test/section/305",1),
            (305,0,"link","https://fixture.test/",1)])
        self.pin()
        sample=graph_studio(self.db,limit=250)
        full=graph_studio(self.db,limit=250,aggregation="full")
        self.assertEqual(sample["sampled_occurrences"],10_000)
        self.assertTrue(sample["edges_truncated"])
        self.assertEqual(full["sampled_occurrences"],10007)
        self.assertFalse(full["edges_truncated"])
        self.assertEqual(full["outside_sample_occurrences"],2)
        self.assertTrue(full["pages_truncated"])
        self.assertEqual(sum(r["occurrences"] for r in full["links"]),10005)
        # Compare both modes on identical address-limited page prefix.
        with patch("workspace_app.graph_studio.ADDRESS_BUDGET",300):
            limited=graph_studio(self.db,limit=250,aggregation="full")
        self.assertTrue(limited["page_byte_limit_reached"])
        self.assertTrue(limited["pages_truncated"])
        self.assertEqual(sum(r["occurrences"] for r in limited["links"])+limited["outside_sample_occurrences"],limited["sampled_occurrences"])

    def test_cap_rejects_without_partial_result_or_slot_leak(self):
        with patch("workspace_app.graph_studio.FULL_EDGE_LIMIT",3):
            with self.assertRaisesRegex(ValueError,"edge budget exceeded"):
                graph_studio(self.db,aggregation="full")
        with patch("workspace_app.graph_studio.FULL_EDGE_LIMIT",4):
            self.assertEqual(graph_studio(self.db,aggregation="full")["sampled_occurrences"],4)
        self.assertFalse(_FULL_SLOT.locked())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM edge").fetchone()[0],10)

    def test_deadline_and_busy_slot(self):
        with patch("workspace_app.graph_studio.FULL_SECONDS",-1):
            with self.assertRaisesRegex(ValueError,"read budget"):
                graph_studio(self.db,aggregation="full")
        self.assertFalse(_FULL_SLOT.locked())
        self.assertEqual(self.db.execute("SELECT 1").fetchone()[0],1)
        with _FULL_SLOT:
            with self.assertRaisesRegex(ValueError,"already running"):
                graph_studio(self.db,aggregation="full")
            self.assertEqual(graph_studio(self.db)["aggregation"],"sample")
        self.assertEqual(graph_studio(self.db,aggregation="full")["sampled_occurrences"],4)

    def test_requires_read_only_snapshot_and_valid_mode(self):
        self.db.rollback()
        with self.assertRaisesRegex(ValueError,"pinned read-only"):
            graph_studio(self.db,aggregation="full")
        self.db.execute("PRAGMA query_only=OFF")
        self.db.execute("BEGIN")
        with self.assertRaisesRegex(ValueError,"pinned read-only"):
            graph_studio(self.db,aggregation="full")
        for value in (None,"auto",1,[]):
            with self.assertRaises(ValueError):
                graph_studio(self.db,aggregation=value)

    def test_unavailable_edge_index_and_empty_page_sample(self):
        self.writable()
        self.db.execute("DROP TABLE edge")
        self.pin()
        full=graph_studio(self.db,aggregation="full")
        self.assertFalse(full["edge_index_available"])
        self.assertEqual(full["sampled_occurrences"],0)
        self.writable()
        self.db.execute("DELETE FROM task")
        self.pin()
        full=graph_studio(self.db,aggregation="full")
        self.assertEqual((full["sampled_pages"],full["links"]), (0,[]))

    def test_pinned_snapshot_excludes_concurrent_write(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"graph.sqlite"
            writer=sqlite3.connect(path)
            reader=None
            try:
                writer.execute("PRAGMA journal_mode=WAL")
                writer.executescript("CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,http_status INTEGER,UNIQUE(kind,url)); CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER);")
                writer.execute("INSERT INTO task VALUES(1,'page','https://fixture.test/',200)")
                writer.execute("INSERT INTO edge VALUES(1,0,'link','https://fixture.test/',1)")
                writer.commit()
                reader=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
                reader.row_factory=sqlite3.Row
                reader.execute("PRAGMA query_only=ON")
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT COUNT(*) FROM edge").fetchone()[0],1)
                writer.execute("INSERT INTO edge VALUES(1,1,'link','https://fixture.test/',1)")
                writer.commit()
                self.assertEqual(graph_studio(reader,aggregation="full")["sampled_occurrences"],1)
                reader.rollback()
                reader.execute("BEGIN")
                self.assertEqual(graph_studio(reader,aggregation="full")["sampled_occurrences"],2)
            finally:
                if reader:reader.close()
                writer.close()

if __name__=="__main__":unittest.main()
