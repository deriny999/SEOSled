"""Tests for exact product-preview differences and bounded observed population."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import agenty_dev29_matrix as m

class MatrixContracts(unittest.TestCase):
    def test_preview_diff_tracks_variant_values_not_just_count(self):
        a={"id":1,"variants":[{"sku":"A","price":12,"inStock":True}],"scrapedAt":"a"}
        b={"id":1,"variants":[{"sku":"A","price":15,"inStock":True}],"scrapedAt":"b"}
        self.assertEqual(m.differences(a,b),[("scrapedAt",),("variants",0,"price")])
        self.assertEqual(m.differences(a,a),[])
        self.assertEqual(m.differences({"x":True},{"x":1}),[("x",)])
        self.assertEqual(m.differences({"x":[1]},{"x":[1,2]}),[("x","length")])
    def test_observed_population_excludes_unresolved(self):
        sizes=[20]*4+[6,13]+[20]*5
        groups=[{"pages":[f"group-{i}-{j}" for j in range(n)],"lineage":{"unresolved_url":"unresolved"}} for i,n in enumerate(sizes)]
        with patch.object(m,"prior",return_value={}),patch.object(m,"baseline",side_effect=lambda r,i:(None,groups[i])):
            plan=m.prepare(Path("."))
            self.assertEqual((plan["observed"],plan["planned"],plan["unresolved"]),(199,200,1))
            self.assertEqual(len(plan["groups"]),11)
            groups[4]["lineage"]["unresolved_url"]=groups[4]["pages"][0]
            with self.assertRaisesRegex(ValueError,"unresolved"):m.prepare(Path("."))
    def test_duplicate_population_rejected(self):
        with patch.object(m,"prior",return_value={}),patch.object(m,"baseline",return_value=(None,{"pages":["dup"]})):
            with self.assertRaisesRegex(ValueError,"disjoint"):m.prepare(Path("."))
    def test_worker_failure_preserves_plan_and_blocks_admission(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"new"
            with patch.object(m,"prepare",return_value={"observed":199}),patch.object(m,"worker",side_effect=ValueError("fixture failed")) as w,patch.object(m,"seal") as s:
                with self.assertRaisesRegex(ValueError,"fixture failed"):m.run(Path(d),out,1)
                w.assert_called_once_with(Path(d),out,0);s.assert_not_called()
                self.assertTrue((out/"plan.json").is_file());self.assertFalse((out/"summary.json").exists())
    def test_existing_output_and_worker_cap(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(m,"prepare") as p,patch.object(m,"worker") as w:
                with self.assertRaises(FileExistsError):m.run(Path(d),Path(d),1)
                with self.assertRaisesRegex(ValueError,"bounded"):m.run(Path(d),Path(d)/"new",3)
                p.assert_not_called();w.assert_not_called()
if __name__=="__main__":unittest.main()
