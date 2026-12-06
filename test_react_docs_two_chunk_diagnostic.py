"""Exact missing-chunk diagnostic contracts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import react_docs_two_chunk_diagnostic as d

class ChunkDiagnosticTests(unittest.TestCase):
    def test_expected_chunk_registration(self):
        u=next(x for x in d.EXTRAS if "/834." in x)
        good=b'(self.webpackChunk_N_E=self.webpackChunk_N_E||[]).push([[834],{}]);'
        d.chunk_body(u,good)
        for body in (good.replace(b"834",b"921"),b"<html>Unavailable</html>",b"",good+b"\0"):
            with self.assertRaisesRegex(ValueError,"chunk registration"):d.chunk_body(u,body)
    def test_existing_capture_refused_before_loading_or_network(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);d.destination(root).mkdir()
            with patch.object(d,"selection") as selection,patch.object(d.assets,"capture") as capture:
                with self.assertRaisesRegex(ValueError,"already attempted"):d.capture(root)
                selection.assert_not_called();capture.assert_not_called()
    def test_reference_projection_preserves_link_multiplicity(self):
        fields={"titles":["A"],"h1":["A"],"descriptions":[],"meta_robots":[],"canonicals":[],"anchors":["/x","/x"]}
        a={"fields":fields}
        self.assertTrue(d.compare_reference(a,{"fields":dict(fields,react_attached=True)}))
        self.assertFalse(d.compare_reference(a,{"fields":dict(fields,anchors=["/x"])}))
if __name__=="__main__":unittest.main()
