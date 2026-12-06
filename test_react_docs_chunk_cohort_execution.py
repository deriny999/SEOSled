"""Offline admission and durable-pair contracts for final React diagnostics."""
import tempfile
from pathlib import Path
from copy import deepcopy
import unittest
from unittest.mock import patch
from experiments import react_docs_chunk_cohort_execution as e

def master():
    return {"through":23,"observed":206,"assets":21,"max_cohort":20,
            "network_requests":0,"browser_runs":0,"accepted_diagnostic":False,
            "source_union_sha256":"union","extension_manifest_sha256":"extension",
            "excluded_pages":["old"],"cohorts":[
                {"index":1,"pages":["a"],"witnesses":[{"url":"a"}],"prior_errors":{"chunk":1}},
                {"index":2,"pages":["b"],"witnesses":[{"url":"b"}],"prior_errors":{"chunk":2}}]}
class CohortExecutionTests(unittest.TestCase):
    def test_complete_plan_required_and_recomputed(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);a=r/"a.json";b=r/"b.json";p=master()
            raw=e.encoded(p);a.write_bytes(raw);b.write_bytes(raw)
            with patch.object(e.cohorts,"prepare_inputs",return_value=(p,{}, {}, {})) as prep:
                self.assertEqual(e.inputs(r,a,b,e.digest(raw))[0],p)
                prep.assert_called_once_with(r,23)
                b.write_bytes(raw+b" ")
                with self.assertRaisesRegex(ValueError,"paired final"):e.inputs(r,a,b,e.digest(raw))
                p["observed"]=147
                a.write_bytes(e.encoded(p));b.write_bytes(a.read_bytes())
                with self.assertRaisesRegex(ValueError,"complete planned"):e.inputs(r,a,b,e.digest(a.read_bytes()))
    def test_changed_recomputed_plan_refused(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);p=master();a=r/"plan.json";a.write_bytes(e.encoded(p))
            q=deepcopy(p);q["source_union_sha256"]="changed"
            with patch.object(e.cohorts,"prepare_inputs",return_value=(q,{}, {}, {})):
                with self.assertRaisesRegex(ValueError,"recomputed"):e.inputs(r,a,a,e.digest(a.read_bytes()))
    def test_population_and_index_bounds(self):
        p=master()
        self.assertEqual(e.cohort_plan(p,1,[])["pages"],["a"])
        for i in (True,0,3):
            with self.assertRaisesRegex(ValueError,"cohort index"):e.cohort_plan(p,i,[])
        with self.assertRaisesRegex(ValueError,"sequence"):e.cohort_plan(p,2,[])
        p["cohorts"][0]["pages"]=["old"]
        with self.assertRaisesRegex(ValueError,"population"):e.cohort_plan(p,1,[])
    def test_prior_pair_recomputed_and_required(self):
        p=master();prior={"a":{},"b":{}}
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);f=e.pair_path(r,1);f.parent.mkdir()
            with self.assertRaisesRegex(ValueError,"lacks paired"):e.admission(r,p,2,{}, {},prior)
            raw=e.encoded({"cohort":1,"accepted_partial_scope":True});f.write_bytes(raw)
            with patch.object(e,"pair_evidence",return_value={"cohort":1,"accepted_partial_scope":True}):
                q=e.admission(r,p,2,{}, {},prior)
                self.assertEqual(q["accepted_prior"],[{"cohort":1,"pair_sha256":e.digest(raw)}])
                f.write_bytes(e.encoded({"cohort":1,"accepted_partial_scope":False}))
                with self.assertRaisesRegex(ValueError,"prior diagnostic pair"):e.admission(r,p,2,{}, {},prior)
    def test_run_only_selected_pages(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);p=master()
            with patch.object(e.new,"run_prepared",return_value="ok") as run:
                self.assertEqual(e.run(r,p,1,{}, {},{"a":1,"b":2},"py314"),"ok")
                self.assertEqual(run.call_args.args[0]["pages"],["a"])
                self.assertEqual(run.call_args.args[3],{"a":1})
                self.assertEqual(run.call_args.args[-1],"py314")
    def test_pair_rejects_real_observation_or_edge_change(self):
        a=([{"kind":"page","url":"a","observation":{"title":"a","rendering":{"trace":1}}}],[(1,)],[(2,)])
        b=deepcopy(a);b[0][0]["observation"]["rendering"]={"trace":2}
        self.assertEqual(e.paired_projections([a],[b]),{"rendering":1,"fetch_evidence":0})
        b[0][0]["observation"]["title"]="b"
        with self.assertRaisesRegex(ValueError,"cross-version"):e.paired_projections([a],[b])
        b=deepcopy(a);b[1][0]=(3,)
        with self.assertRaisesRegex(ValueError,"cross-version"):e.paired_projections([a],[b])
    def test_seal_refuses_overwrite(self):
        p=master()
        with tempfile.TemporaryDirectory() as d:
            r=Path(d);f=e.pair_path(r,1);f.parent.mkdir()
            with patch.object(e,"pair_evidence",return_value={"cohort":1,"pages":["a"]}):
                e.seal(r,p,1,{}, {},{"a":{}})
                raw=f.read_bytes()
                with self.assertRaises(FileExistsError):e.seal(r,p,1,{}, {},{"a":{}})
                self.assertEqual(raw,f.read_bytes())
    def test_final_reconciles_exact_population_and_pair_bytes(self):
        p=master();p.update(affected=3,remaining=2,previously_diagnosed=1,
                           prior_errors={"chunk":4},prior_summary_sha256={"old":"hash"})
        def evidence(root,plan,records,kinds,prior):
            return {"cohort":plan["cohort"],"pages":plan["pages"],"prior_errors":plan["prior_errors"],
                    "counts":{"prior_basic_unchanged":1},"durable":{v:{"tasks":2} for v in e.VERSIONS}}
        with tempfile.TemporaryDirectory() as d,patch.object(e,"pair_evidence",side_effect=evidence):
            r=Path(d);prior={"a":{},"b":{}}
            with self.assertRaisesRegex(ValueError,"missing final"):e.final_evidence(r,p,{}, {},prior)
            f=e.pair_path(r,1);f.parent.mkdir()
            first=e.cohort_plan(p,1,[]);f.write_bytes(e.encoded(evidence(r,first,{}, {},{})))
            second=e.cohort_plan(p,2,[{"cohort":1,"pair_sha256":e.digest(f.read_bytes())}])
            g=e.pair_path(r,2);g.write_bytes(e.encoded(evidence(r,second,{}, {},{})))
            result=e.final_evidence(r,p,{}, {},prior)
            self.assertEqual(result["newly_diagnosed"],2)
            self.assertEqual(result["previously_diagnosed"],1)
            self.assertFalse(result["full_dom_claim"])
            self.assertEqual(result["new_cohort_prior_error_events"],{"chunk":3})
            self.assertEqual(result["new_cohort_counts"],{"prior_basic_unchanged":2})
            with self.assertRaisesRegex(ValueError,"population"):e.final_evidence(r,p,{}, {},{**prior,"extra":{}})
            g.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"pair identity"):e.final_evidence(r,p,{}, {},prior)

if __name__=="__main__":unittest.main()

