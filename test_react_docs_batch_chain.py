"""Offline contracts for the fixed, reviewed React.dev batch chain."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import react_docs_batch_chain as c

def fake_plan():
    return {"pilot_pages":["https://react.dev/learn/pilot"],
            "batches":[[{"url":f"https://react.dev/learn/b{i}-{j}"} for j in range(3)] for i in range(1,6)]}
def pair(p,index):
    return {"batch":index,"manifest_sha256":f"manifest-{index}","pages":[r["url"] for r in p["batches"][index-1]]}

class ChainTests(unittest.TestCase):
    def test_next_scope_bound_to_anchor(self):
        p=fake_plan()
        with tempfile.TemporaryDirectory() as d,patch.object(c.scale,"get_plan",return_value=(p,"plan")),patch.object(c.first,"prior",return_value={"batch":2}),patch.object(c,"pair_evidence",return_value=pair(p,2)) as review:
            root=Path(d);lineage=c.next_lineage(root,3)
            self.assertEqual(lineage["pages"],[r["url"] for r in p["batches"][2]])
            self.assertEqual(lineage["max_requests"],4)
            self.assertEqual(lineage["accepted_prior"],[{"batch":2,"manifest_sha256":"manifest-2","pair_sha256":c.scale.digest(c.encoded(pair(p,2)))}])
            review.assert_called_once_with(root,2,{"batch":2},anchor=True)
            for i in (0,1,2,6,True):
                with self.assertRaisesRegex(ValueError,"continuation index"):c.next_lineage(root,i)
    def test_missing_or_changed_prior_pair_blocks_later_scope(self):
        p=fake_plan()
        with tempfile.TemporaryDirectory() as d,patch.object(c.scale,"get_plan",return_value=(p,"plan")),patch.object(c.first,"prior",return_value={}),patch.object(c,"pair_evidence",side_effect=lambda root,i,l,**kw:pair(p,i)):
            root=Path(d)
            with self.assertRaisesRegex(ValueError,"lacks paired acceptance"):c.next_lineage(root,4)
            f=c.pair_path(root,3);f.parent.mkdir();f.write_bytes(c.encoded(pair(p,3)))
            got=c.next_lineage(root,4)
            self.assertEqual([x["batch"] for x in got["accepted_prior"]],[2,3])
            self.assertEqual(got["accepted_prior"][-1]["pair_sha256"],c.first.digest(f))
            f.write_bytes(c.encoded(dict(pair(p,3),manifest_sha256="changed")))
            with self.assertRaisesRegex(ValueError,"prior paired receipt"):c.next_lineage(root,4)
    def test_overlap_with_prior_pages_refused(self):
        p=fake_plan();p["batches"][2][0]["url"]=p["batches"][1][0]["url"]
        with patch.object(c.scale,"get_plan",return_value=(p,"plan")),patch.object(c.first,"prior",return_value={}),patch.object(c,"pair_evidence",return_value=pair(p,2)):
            with self.assertRaisesRegex(ValueError,"nonoverlapping"):c.next_lineage(Path("."),3)
    def test_capture_is_single_batch_and_existing_destination_fails(self):
        p=fake_plan()
        with tempfile.TemporaryDirectory() as d,patch.object(c,"next_lineage",return_value={"batch":3}),patch.object(c.scale,"get_plan",return_value=(p,"plan")),patch.object(c.scale,"_capture_fixed_batch") as collector,patch.object(c.first,"read",return_value={"continuation":{"batch":3}}):
            root=Path(d);later=c.destination(root,4);later.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError,"later batch"):c.capture(root,3)
            collector.assert_not_called();later.rmdir()
            c.capture(root,3);collector.assert_called_once_with(*c.paths(root),3,root,c.destination(root,3),lineage={"batch":3})
            c.destination(root,3).mkdir()
            with self.assertRaisesRegex(ValueError,"already attempted"):c.capture(root,3)
            self.assertEqual(collector.call_count,1)
    def test_source_stage_does_not_create_acceptance(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=c.review_dir(root,3,"py314");out.mkdir()
            with patch.object(c,"next_lineage",return_value={"batch":3}),patch.object(c.first,"read",return_value={"continuation":{"batch":3}}),patch.object(c.scale,"replay_source") as source,patch.object(c.scale,"replay_dom") as dom,patch.object(c.first,"verify_batch",return_value={"manifest_sha256":"capture"}) as verify:
                c.replay(root,3,"py314","source")
                source.assert_called_once();dom.assert_not_called();verify.assert_not_called()
                self.assertFalse((out/"continuation-acceptance.json").exists())
                c.replay(root,3,"py314","browser")
                dom.assert_called_once();verify.assert_called_once()
                self.assertTrue((out/"continuation-acceptance.json").is_file())
    def test_pair_seal_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=c.pair_path(root,3);p.parent.mkdir()
            with patch.object(c,"next_lineage",return_value={}),patch.object(c,"pair_evidence",return_value={"batch":3}):
                c.seal(root,3)
                original=p.read_bytes()
                with self.assertRaises(FileExistsError):c.seal(root,3)
                self.assertEqual(p.read_bytes(),original)
    def test_nontrace_only_removes_declared_metadata(self):
        t={"kind":"page","url":"https://react.dev/learn/x","state":"done","observation":{"h1":["Title"],"rendering":{"trace":1},"fetch_evidence":{"trace":2},"canonical":[]}}
        result=c.nontrace([t])[0]
        self.assertEqual(result["observation"],{"h1":["Title"],"canonical":[]})
        self.assertIn("rendering",t["observation"])
    def test_render_reservation_projection_and_unfinished_request(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);db=root/"crawl.sqlite";u="https://react.dev/learn/x";a="https://react.dev/_next/static/chunks/a.js"
            con=sqlite3.connect(db)
            con.executescript("create table task(id integer primary key,url text);create table render_request(task_id integer,url text,kind text,http_status integer,error text,reused_from integer,finished real);")
            con.execute("insert into task values(1,?)",(u,))
            con.execute("insert into render_request values(1,?,'render_asset',200,'',null,1)",(a,))
            con.commit()
            tasks=[{"kind":"page","url":u,"observation":{"rendering":{"requests":[{"url":a,"kind":"render_asset","status":200,"error":"","reused":False}]}}}]
            self.assertEqual(c.render_reservations(root,tasks),1)
            con.execute("update render_request set finished=null");con.commit()
            with self.assertRaisesRegex(ValueError,"unfinished render reservation"):c.render_reservations(root,tasks)
            con.execute("update render_request set finished=2,http_status=404");con.commit()
            with self.assertRaisesRegex(ValueError,"durable render-request projection"):c.render_reservations(root,tasks)
            con.close()
if __name__=="__main__":unittest.main()
