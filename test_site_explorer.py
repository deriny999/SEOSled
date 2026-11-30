"""Site Explorer projections over stored observations; no outbound network."""
import sqlite3
import unittest

from workspace_app.site_explorer import neighborhood, task_page

BASE="https://fixture.test/"


class SiteExplorerTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
            CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,state TEXT,attempts INTEGER,
                http_status INTEGER,reason TEXT,observation TEXT,UNIQUE(kind,url));
            CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,
                in_scope INTEGER,PRIMARY KEY(source_id,position));
            CREATE INDEX explorer_internal_target ON edge(target,relation,source_id) WHERE in_scope=1;
        """)
        self.db.executemany("INSERT INTO task VALUES(?,?,?,?,?,?,?,?)",[
            (1,"page",BASE,"done",1,200,"html",'{"title":"Home","rendering":{"status":"complete"}}'),
            (2,"page",BASE+"item","done",1,200,"html",'{"title":"Item","rendering":{"status":"partial"}}'),
            (3,"page",BASE+"missing","done",1,404,"http_status",'{}'),
            (4,"page",BASE+"pending","pending",0,None,None,None),
            (5,"asset",BASE+"style.css","done",1,200,"asset",'{}'),
            (6,"page",BASE+"legacy","done",1,200,"html","invalid-json"),
            (7,"page",BASE+"redirect","done",1,301,"redirect",'{}'),
        ])
        self.db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
            (1,0,"link",BASE+"item",1),
            (1,1,"link",BASE+"item",1),
            (1,2,"link",BASE+"missing",1),
            (1,3,"link",BASE+"unqueued",1),
            (1,4,"link","https://outside.test/",0),
            (1,5,"canonical",BASE+"item",1),
            (1,6,"static_link",BASE+"legacy",1),
            (2,0,"link",BASE,1),
            (7,0,"redirect",BASE+"item",1),
        ])
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")

    def page(self,**kwargs):
        return task_page(self.db,**({"after_id":0,"limit":100,"kind":"page","query":"","state":None}|kwargs))

    def test_http_and_render_filters_are_observed_not_inferred(self):
        self.assertEqual([r["id"] for r in self.page(http="4xx")["tasks"]],[3])
        self.assertEqual([r["id"] for r in self.page(http="404")["tasks"]],[3])
        self.assertEqual([r["id"] for r in self.page(http="none")["tasks"]],[4])
        self.assertEqual([r["id"] for r in self.page(http="3xx")["tasks"]],[7])
        self.assertEqual([r["id"] for r in self.page(http="2xx",rendering="partial")["tasks"]],[2])
        self.assertEqual([r["id"] for r in self.page(rendering="unrecorded")["tasks"]],[3,4,6,7])
        self.assertIsNone(self.page(query="legacy")["tasks"][0]["title"])
        self.assertEqual(self.page(query="ITEM")["tasks"][0]["title"],"Item")
        self.assertEqual(self.page(query="' OR 1=1 --")["tasks"],[])

    def test_keyset_paging_and_filter_intersection(self):
        first=self.page(limit=2,state="done")
        self.assertEqual([r["id"] for r in first["tasks"]],[1,2])
        self.assertTrue(first["has_more"])
        second=self.page(limit=2,state="done",after_id=first["next_after_id"])
        self.assertEqual([r["id"] for r in second["tasks"]],[3,6])
        third=self.page(limit=2,state="done",after_id=second["next_after_id"])
        self.assertEqual([r["id"] for r in third["tasks"]],[7])
        self.assertFalse(third["has_more"])

    def test_sort_all_filtered_rows_keyset_and_nulls(self):
        for sort in ("url","http","attempts","state","id","title","reason","kind","rendering"):
            for direction in ("asc","desc"):
                expected=[r["id"] for r in self.page(sort=sort,direction=direction)["tasks"]]
                cursor=0;actual=[]
                for _ in range(6):
                    page=self.page(sort=sort,direction=direction,after_id=cursor,limit=2)
                    actual.extend(r["id"] for r in page["tasks"])
                    if not page["has_more"]:break
                    cursor=page["next_after_id"]
                self.assertEqual(actual,expected)
                self.assertEqual(len(set(actual)),6)
        self.assertEqual([r["id"] for r in self.page(sort="http",direction="desc")["tasks"]],[3,7,1,2,6,4])
        self.assertEqual([r["id"] for r in self.page(sort="url",http="2xx")["tasks"]],[1,2,6])
        for kw in ({"sort":"id;DROP TABLE task"},{"direction":"bad"},{"sort":"url","after_id":999}):
            with self.assertRaises(ValueError):self.page(**kw)

    def test_title_search_unicode_and_filter_intersection(self):
        self.assertEqual([r["id"] for r in self.page(query="HOME",search_by="title")["tasks"]],[1])
        self.assertEqual(self.page(query="home",search_by="url")["tasks"],[])
        self.db.execute("PRAGMA query_only=OFF")
        self.db.execute("UPDATE task SET observation=? WHERE id=2",('{"title":"Пример СТРАНИЦЫ"}',))
        self.db.execute("PRAGMA query_only=ON")
        self.assertEqual([r["id"] for r in self.page(query="страницы",search_by="both",http="2xx")["tasks"]],[2])
        self.assertEqual(self.page(query="страницы",search_by="title",http="4xx")["tasks"],[])
        self.assertEqual(self.page(http="1xx")["tasks"],[])
        with self.assertRaises(ValueError):self.page(search_by="bad")

    def test_graph_deduplicates_occurrences_and_preserves_missing_task(self):
        result=neighborhood(self.db,1)
        self.assertTrue(result["available"])
        self.assertEqual(result["coverage"],"bounded_observed_neighborhood")
        self.assertEqual([r["id"] for r in result["incoming"]],[2])
        self.assertEqual([r["url"] for r in result["outgoing"]],[BASE+"item",BASE+"missing",BASE+"unqueued"])
        self.assertEqual(result["outgoing"][0]["occurrences"],2)
        self.assertEqual(result["outgoing"][1]["http_status"],404)
        self.assertIsNone(result["outgoing"][2]["id"])
        self.assertIsNone(result["outgoing"][2]["http_status"])
        self.assertFalse(result["outgoing_more"])

    def test_graph_relation_and_bound(self):
        self.assertEqual(neighborhood(self.db,1,relation="canonical")["outgoing"][0]["id"],2)
        self.assertEqual(neighborhood(self.db,1,relation="static_link")["outgoing"][0]["id"],6)
        self.assertEqual(neighborhood(self.db,2,relation="redirect")["incoming"][0]["id"],7)
        result=neighborhood(self.db,1,limit=1)
        self.assertEqual(len(result["outgoing"]),1)
        self.assertTrue(result["outgoing_more"])
        self.assertEqual(neighborhood(self.db,5)["reason"],"page_only")

    def test_legacy_edge_index_absence_and_invalid_filters(self):
        self.db.execute("PRAGMA query_only=OFF")
        self.db.execute("DROP INDEX explorer_internal_target")
        self.db.execute("PRAGMA query_only=ON")
        self.assertEqual(neighborhood(self.db,1)["outgoing"][0]["occurrences"],2)
        self.db.execute("PRAGMA query_only=OFF")
        self.db.execute("DROP TABLE edge")
        self.db.execute("PRAGMA query_only=ON")
        self.assertEqual(neighborhood(self.db,1)["reason"],"edges_unavailable")
        for kwargs in ({"http":"0xx"},{"http":"bad"},{"rendering":"unknown"}):
            with self.assertRaises(ValueError):self.page(**kwargs)
        with self.assertRaises(ValueError):neighborhood(self.db,1,limit=21)
        with self.assertRaises(ValueError):neighborhood(self.db,1,relation="unknown")
        with self.assertRaises(KeyError):neighborhood(self.db,100)


if __name__=="__main__":
    unittest.main()
