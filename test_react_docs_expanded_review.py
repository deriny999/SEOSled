"""Offline admission and evidence controls for the expanded React review."""
from pathlib import Path
from unittest.mock import patch
import importlib.util
import json
import tempfile
import unittest
from experiments import react_docs_expanded_review as r

class ExpandedReactTests(unittest.TestCase):
    def test_original_union_immutable(self):
        with patch.object(r.union,"population",return_value=({}, {}, ())),patch.object(r.chain,"next_lineage") as chain:
            with self.assertRaisesRegex(ValueError,"original union identity"):r.population(Path("."),5)
            chain.assert_not_called()
    def test_scope_bound(self):
        with patch.object(r.union,"population") as p:
            for x in (3,24,True):
                with self.assertRaisesRegex(ValueError,"scope"):r.population(Path("."),x)
            p.assert_not_called()
    def test_unverified_reference_is_not_content_match(self):
        # Reject before accessing independent parser / browser-only libraries.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);part=root/"prior";part.mkdir();u="https://react.dev/learn/example"
            old={u:{"address_verified":True,"fields":{"react_attached":True},"served":{u:1}}}
            a=json.dumps(old).encode();b=b"{}"
            (part/"reference.json").write_bytes(a);(part/"snapshot.json").write_bytes(b)
            group={"folder":"prior","pages":[u],"reference_sha256":r.digest(a),"snapshot_sha256":r.digest(b)}
            ref={u:{"address_verified":False,"fields":{"react_attached":True},"served":{u:1}}}
            with patch.object(r,"projection",return_value=([{"kind":"page","url":u,"observation":{}}],[],[])):
                with self.assertRaisesRegex(ValueError,"fresh reference witness"):r.compare_group(root,group,part,ref)
    def test_existing_output_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(r,"browser_inputs",return_value=({}, {}, {})),patch.object(r.browser,"reference") as ref:
                with self.assertRaises(FileExistsError):r.content_reference(root,4,root)
                ref.assert_not_called()
    def test_prior_content_binding_requires_both_receipts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(r,"browser_inputs",return_value=({"groups":[]}, {}, {})),patch.object(r.browser,"reference") as ref:
                with self.assertRaisesRegex(ValueError,"complete prior content binding"):
                    r.content_reference(root,6,root/"new",previous=root/"old")
                self.assertFalse((root/"new").exists())
                ref.assert_not_called()
    def test_prior_group_order_is_immutable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);old=root/"old";old.mkdir()
            (old/"plan.json").write_bytes(r.encoded({"through_batch":5,"groups":[{"pages":["b"]}]}))
            with patch.object(r,"browser_inputs",return_value=({"groups":[{"pages":["a"]},{"pages":["b"]}]}, {}, {})),patch.object(r,"content_evidence") as ev:
                with self.assertRaisesRegex(ValueError,"prior content prefix"):
                    r.content_reference(root,6,root/"new",previous=old,previous_receipt=root/"receipt")
                ev.assert_not_called()
                self.assertFalse((root/"new").exists())
if __name__=="__main__":unittest.main()
