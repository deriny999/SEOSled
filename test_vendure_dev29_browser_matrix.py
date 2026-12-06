"""Offline controls for the fixed Vendure browser regression."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import vendure_dev29_browser_matrix as m

class BrowserMatrixTests(unittest.TestCase):
    def test_prepare_refuses_duplicate_page(self):
        with patch.object(m,"baseline",return_value=(None,None,None,None,{"pages":["same"]})):
            with self.assertRaisesRegex(ValueError,"disjoint"):m.prepare(Path("."))
    def test_prepare_requires_exact_200_distinct_pages(self):
        def baseline(root,i):
            return None,None,None,None,{"batch":i,"pages":[f"page-{i}-{j}" for j in range(20)]}
        with patch.object(m,"baseline",side_effect=baseline):
            plan=m.prepare(Path("."))
            self.assertEqual(plan["pages"],200)
            self.assertEqual(len(plan["batches"]),10)
            self.assertEqual(plan["asset_sha256"],m.ASSET_SHA)
            self.assertEqual(plan["network_replay"],0)
    def test_worker_failure_stops_later_admission(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"new"
            with patch.object(m,"prepare",return_value={"pages":200}), \
                    patch.object(m,"worker",side_effect=ValueError("fixture failure")) as worker, \
                    patch.object(m,"summarize") as summary:
                with self.assertRaisesRegex(ValueError,"fixture failure"):m.run(Path(d),out,1)
                worker.assert_called_once_with(Path(d),out,0)
                summary.assert_not_called()
                self.assertTrue((out/"plan.json").is_file())
                self.assertFalse((out/"summary.json").exists())
    def test_existing_output_refused_before_replay(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            with patch.object(m,"prepare") as prepare,patch.object(m,"worker") as worker:
                with self.assertRaises(FileExistsError):m.run(out,out,2)
                prepare.assert_not_called();worker.assert_not_called()
    def test_invalid_worker_bound_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"new"
            for n in (0,3):
                with self.assertRaisesRegex(ValueError,"bounded"):m.run(Path(d),p,n)
                self.assertFalse(p.exists())

if __name__=="__main__":unittest.main()
