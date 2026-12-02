"""Offline scope contracts for the actual local WooCommerce Spider experiment."""
import unittest
import sqlite3
from experiments.woocommerce_live_spider_review import BASE,admitted,http_root_key
from experiments.woocommerce_sealed_js_scale import select
from experiments.specsqa_graph_arbitration import verify
from experiments.specsqa_runtime_profile import sample
from experiments.woocommerce_live_spider_resume import task_receipts

class WooLiveSpiderReviewTests(unittest.TestCase):
    def test_admitted_catalogue_and_maps(self):
        for kind,path in [
            ("robots","/robots.txt"),("sitemap","/wp-sitemap.xml"),
            ("sitemap","/wp-sitemap-posts-product-1.xml"),
            ("sitemap","/wp-sitemap-taxonomies-product_cat-1.xml"),
            ("page","/shop/"),("page","/shop/page/2/"),
            ("page","/shop/?orderby=price"),("page","/product/lab-product-1050/"),
            ("page","/product-category/lab-dept-10/lab-cat-10-3/"),
            ("page","/product-category/lab-dept-1/page/2/")]:
            with self.subTest(kind=kind,path=path):
                self.assertTrue(admitted(kind,BASE+path))

    def test_actions_or_arbitrary_routes_never_admitted(self):
        for kind,path in [
            ("page","/shop/?add-to-cart=1"),("page","/cart/"),
            ("page","/checkout/"),("page","/my-account/"),
            ("page","/wp-admin/"),("page","/?wc-ajax=get_refreshed_fragments"),
            ("page","/product/lab-product-0001/?add-to-cart=1"),
            ("page","/product/lab-product-1051/"),("page","/shop/page/0/"),
            ("page","/shop/?orderby=price&add-to-cart=1"),
            ("page","/shop/?orderby=price#x"),("page","/shop/?orderby=price%00"),
            ("page","/shop/../wp-admin/"),("page","/shop/%2e%2e/wp-admin/"),
            ("sitemap","/wp-sitemap-posts-product-1.xml?action=x"),
            ("sitemap","/wp-sitemap-foo-1.xml"),("robots","/robots.txt?x=1"),
            ("asset","/wp-includes/js/jquery/jquery.min.js")]:
            with self.subTest(kind=kind,path=path):
                self.assertFalse(admitted(kind,BASE+path))

    def test_http_root_key_only_supplies_empty_path(self):
        self.assertEqual(http_root_key(BASE),BASE+"/")
        self.assertEqual(http_root_key(BASE+"?"),BASE+"/?")
        self.assertEqual(http_root_key(BASE+"?b=2&a=1"),BASE+"/?b=2&a=1")
        for value in (BASE+"/a//b","https://example.test/x?b=%e9&a=1",
                      "mailto:user@example.test","https://example.test/a/../b"):
            self.assertEqual(http_root_key(value),value)

    def test_stratified_js_selection(self):
        rows={BASE+p:None for p in ("/shop/","/shop/page/2/","/shop/?orderby=price","/?s=Lab+product+1&post_type=product")}
        rows.update({BASE+f"/product-category/lab-dept-{i}/":None for i in range(1,11)})
        rows.update({BASE+f"/product/lab-product-{i:04}/":None for i in range(1,11)})
        rows.update({BASE+f"/product/lab-product-{i:04}/":None for i in range(20,111,10)})
        # 1..10 includes one variable; add a simple document, remove the
        # eleventh variable, to obtain the expected 10+10 strata.
        rows.pop(BASE+"/product/lab-product-0110/")
        rows[BASE+"/product/lab-product-0011/"]=None
        chosen=select(rows)
        self.assertEqual(len(chosen),20)
        self.assertEqual(chosen,select(dict(reversed(list(rows.items())))))
        self.assertIn(BASE+"/shop/page/2/",chosen)
        self.assertIn(BASE+"/product/lab-product-0100/",chosen)

    def test_graph_arbitration_on_independent_sql(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        try:
            db.executescript("CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,http_status INTEGER); CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER);")
            db.executemany("INSERT INTO task VALUES(?,?,?,?)",[
                (1,"page",BASE+"/uk/a/",200),(2,"robots",BASE+"/robots.txt",200),
                (3,"page",BASE+"/uk/b/",404)])
            db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",[
                (1,0,"link",BASE+"/uk/b/",1),(1,1,"link",BASE+"/uk/b/",1),
                (1,2,"link",BASE+"/uk/unknown/",1),(3,0,"link",BASE+"/uk/a/",1),
                (3,1,"link","https://external.test/",0)])
            row=verify(db,250,2,2)
            self.assertEqual((row["pages"],row["sampled_occurrences"],row["outside_sample_occurrences"],row["pairs"]),(2,4,1,2))
        finally:db.close()

    def test_terminal_receipts_detect_changed_evidence_not_new_pending(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        try:
            db.executescript("""
                CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,state TEXT,attempts INTEGER,http_status INTEGER,reason TEXT,observation TEXT);
                CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,raw TEXT,target TEXT,in_scope INTEGER,context TEXT,container_id INTEGER);
                CREATE TABLE attempt(task_id INTEGER,number INTEGER,http_status INTEGER,reason TEXT);
            """)
            db.execute("INSERT INTO task VALUES(1,'page',?,'done',1,200,'html','{}')",(BASE+"/shop/",))
            db.execute("INSERT INTO attempt VALUES(1,1,200,'html')")
            db.execute("INSERT INTO edge VALUES(1,0,'link','/','http://127.0.0.1:19400/',1,'{}',NULL)")
            original=task_receipts(db)
            self.assertEqual(len(original),1)
            db.execute("INSERT INTO task VALUES(2,'page',?,'pending',0,NULL,NULL,NULL)",(BASE+"/",))
            self.assertEqual(task_receipts(db),original)
            db.execute("UPDATE edge SET raw='/?x' WHERE source_id=1")
            self.assertNotEqual(task_receipts(db),original)
        finally:db.close()

    def test_profile_sample_preserves_size_strata(self):
        rows=[{"size":i+1,"sha256":str(i)} for i in range(16)]
        rows.extend({"size":2*1024**2+i+1,"sha256":str(16+i)} for i in range(6))
        chosen=sample(rows)
        self.assertEqual(len(chosen),16)
        self.assertEqual(sum(r["size"]>2*1024**2 for r in chosen),4)
        self.assertEqual(chosen,sample(list(reversed(rows))))

    def test_scope_cannot_change(self):
        for u in ("http://localhost:19400/shop/","http://127.0.0.1:80/shop/",
                  "https://127.0.0.1:19400/shop/","https://example.test/shop/",
                  "http://u@127.0.0.1:19400/shop/","http://127.0.0.1:19400/shop/\t"):
            self.assertFalse(admitted("page",u))

if __name__=="__main__":unittest.main()
