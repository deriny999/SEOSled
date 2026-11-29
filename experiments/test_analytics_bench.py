"""Regression tests for the experiment, not a production rule evaluator."""
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from experiments.analytics_bench import create_fixture, generated_rows, run_engine, signature, benchmark


class AnalyticsExperimentTests(unittest.TestCase):
    def test_sqlite_matches_independent_identity_oracle(self):
        pages,rules=73,9
        source=list(generated_rows(pages,rules))
        rollup=Counter((phase,rule,status) for phase,_,_,rule,status in source)
        old={identity:(rule,status) for phase,identity,_,rule,status in source if phase==0}
        later={identity:(rule,status) for phase,identity,_,rule,status in source if phase==1}
        expected=[]
        for key in sorted(set(old)|set(later)):
            prior=old.get(key)
            current=later.get(key)
            a=prior[1] if prior else None
            b=current[1] if current else None
            if a=="FAIL":
                outcome="persists" if b=="FAIL" else "resolved" if b=="PASS" else "not_rechecked"
                expected.append((key,prior[0],outcome))
            elif b=="FAIL":
                expected.append((key,current[0],"new"))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            meta=create_fixture(root,pages,rules)
            result=run_engine("sqlite",root,2)["result"]
            self.assertEqual(meta["rows"],len(source))
            self.assertEqual(result["rollup"],[list(k)+[v] for k,v in sorted(rollup.items())])
            self.assertEqual(result["delta"],signature(expected))
            self.assertGreater(result["delta"]["counts"]["not_rechecked"],0)
            for backend in ("duckdb","polars"):
                with self.subTest(backend=backend):
                    candidate=run_engine(backend,root,2)
                    if candidate["status"]=="ok":
                        self.assertEqual(candidate["result"],result)

    def test_benchmark_child_and_conversion_accounting(self):
        with tempfile.TemporaryDirectory() as folder:
            result=benchmark(Path(folder),20,7,2,["sqlite"])
        self.assertEqual(result["backends"][0]["parity"],"reference")
        self.assertEqual(len(result["backends"][0]["query_seconds"]),2)
        self.assertEqual(result["backends"][0]["conversion_seconds"],0)
        self.assertGreater(result["fixture"]["csv_bytes"],0)


if __name__=="__main__":unittest.main()
