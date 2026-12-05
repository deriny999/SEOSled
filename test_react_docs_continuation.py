"""Offline continuation gates; no real target requests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import react_docs_continuation as c

class ContinuationTests(unittest.TestCase):
    def test_exact_capture_destination_and_no_duplicate_attempt(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);dest=c.destination(root)
            with patch.object(c,"prior",return_value={"batch":2}) as prior, \
                    patch.object(c.scale,"_capture_fixed_batch") as collector, \
                    patch.object(c,"read",return_value={"continuation":{"batch":2}}):
                with self.assertRaisesRegex(ValueError,"canonical continuation"):c.capture(root,None,None,root/"other")
                prior.assert_not_called();collector.assert_not_called()
                c.capture(root,None,None,dest)
                collector.assert_called_once_with(None,None,2,root,dest,lineage={"batch":2})
                dest.mkdir(parents=True)
                with self.assertRaisesRegex(ValueError,"already attempted"):c.capture(root,None,None,dest)
                self.assertEqual(collector.call_count,1)
    def test_prior_receipt_rejection_stops_capture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(c,"prior",side_effect=ValueError("reviewed receipt identity")), \
                    patch.object(c.scale,"_capture_fixed_batch") as collector:
                with self.assertRaisesRegex(ValueError,"reviewed receipt"):c.capture(root,None,None,c.destination(root))
                collector.assert_not_called()
    def test_plan_and_engine_rejection(self):
        with patch.object(c,"VERSION","other"),patch.object(c.scale,"get_plan") as plan:
            with self.assertRaisesRegex(ValueError,"engine identity"):c.prior(Path("."),None,None)
            plan.assert_not_called()
        with patch.object(c.scale,"get_plan",return_value=({},"changed")):
            with self.assertRaisesRegex(ValueError,"plan identity"):c.prior(Path("."),None,None)
    def test_mismatch_and_unavailable_not_accepted(self):
        good={"native_verified":9,"reference_verified":9,"reference_react":9,**{f+":match":9 for f in c.FIELDS}}
        self.assertTrue(c.counts_ok(good,9))
        for delta in ({"titles:different":1},{"links:unavailable":1},{"h1:match":8},{"reference_react":8}):
            self.assertFalse(c.counts_ok(dict(good,**delta),9))
    def test_receipt_checksum_and_lineage(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);f=root/"receipt.json";f.write_bytes(b'{"batch":2}')
            self.assertEqual(c.read(f,c.digest(f)),{"batch":2})
            h=c.digest(f);f.write_bytes(b'{"batch":3}')
            with self.assertRaisesRegex(ValueError,"receipt identity"):c.read(f,h)
            with patch.object(c,"prior",return_value={"batch":2}),patch.object(c,"read",return_value={"continuation":{"batch":3}}),patch.object(c.scale,"replay") as replay:
                with self.assertRaisesRegex(ValueError,"continuation binding"):c.replay(root,None,None,c.destination(root),root/"review")
                replay.assert_not_called()

    def test_snapshot_reconciles_link_container_and_terminal_evidence(self):
        from collections import Counter
        import json
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);u="https://react.dev/learn/doc";v=u+"/next"
            info={"status":"partial","capture":{"reason":"captured","final_url":u},
                  "requests":[],"replay_passes":1,"discoveries":[{"url":v,"type":"script","status":"blocked","reason":"robots"}],
                  "denied":[{"url":v,"type":"script","reason":"robots"}]}
            task={"kind":"page","url":u,"state":"done","http_status":200,
                  "observation":{"titles":["Doc"],"h1":["Doc"],"rendering":info}}
            robots={"kind":"robots","url":"https://react.dev/robots.txt"}
            edge=("page",u,0,"link","next",v,1,'{"anchor":"Next"}',"main")
            link={"source_kind":"page","source":u,"relation":"link","raw":"next","target":v,
                  "in_scope":True,"context":{"anchor":"Next","container":"main"}}
            snap={"tasks":[robots,task],"links":[link]}
            def save(): (root/"snapshot.json").write_text(json.dumps(snap),encoding="utf-8")
            save()
            with patch.object(c,"projection",return_value=([task,robots],[edge],[(),()])):
                _,m=c.reviewed_database(root,(u,))
                self.assertEqual(m,{"tasks":2,"edges":1,"attempts":2,"dependency_attempts":0})
                link["context"]["container"]="other";save()
                with self.assertRaisesRegex(ValueError,"edge projection"):c.reviewed_database(root,(u,))
                link["context"]["container"]="main"
                info["discoveries"][0]["status"]="deferred";save()
                with self.assertRaisesRegex(ValueError,"terminal evidence"):c.reviewed_database(root,(u,))
    def test_split_review_never_accepts_source_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/"review";out.mkdir()
            lineage={"batch":2}
            with patch.object(c,"prior",return_value=lineage), \
                    patch.object(c,"read",return_value={"continuation":lineage}), \
                    patch.object(c.scale,"replay_source") as source, \
                    patch.object(c.scale,"replay_dom") as dom, \
                    patch.object(c,"verify_batch",return_value={"manifest_sha256":"capture"}) as verify:
                c.replay(root,None,None,c.destination(root),out,phase="source")
                source.assert_called_once();dom.assert_not_called();verify.assert_not_called()
                self.assertFalse((out/"continuation-acceptance.json").exists())
                c.replay(root,None,None,c.destination(root),out,phase="browser")
                dom.assert_called_once();verify.assert_called_once()
                self.assertTrue((out/"continuation-acceptance.json").exists())
                self.assertEqual(source.call_count,1)
if __name__=="__main__":unittest.main()
