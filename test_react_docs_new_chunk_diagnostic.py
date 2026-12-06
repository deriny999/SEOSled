"""Offline witness admission for already sealed extra React chunks."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import react_docs_new_chunk_diagnostic as d

class NewChunkTests(unittest.TestCase):
    def test_new_affected_pages_only_and_unreviewed_error_refused(self):
        from crawler import Response
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);part=root/"part";part.mkdir()
            old=[f"https://react.dev/old{i}" for i in range(39)]
            primary={f"https://react.dev/static/{i}.js":"script" for i in range(19)}
            extra=dict(d.diag.EXTRAS);records={u:Response(200,b"script") for u in primary}
            full={**records,**{u:Response(200,b"extra") for u in extra}}
            new="https://react.dev/new";chunk=next(iter(extra))
            def row(error):
                return {"errors":[error],"blocked":[{"url":chunk,"type":"script"}]}
            def put(error):
                (part/"reference.json").write_bytes(json.dumps({old[0]:row("old error"),new:row(error)}).encode())
            plan={"groups":[{"folder":"part","reference_sha256":"receipt"}],"union_sha256":"union"}
            with patch.object(d.expanded,"browser_inputs",return_value=(plan,records,primary)), \
                    patch.object(d.diag,"load",return_value=(full,old,{**primary,**extra},{},{})):
                put("Loading chunk 921 failed.")
                p,_,kinds,_=d.prepare(root,6)
                self.assertEqual(p["pages"],[new])
                self.assertEqual(p["prior_errors"],{"Loading chunk 921 failed.":1})
                self.assertEqual(len(kinds),21)
                put("unreviewed runtime exception")
                with self.assertRaisesRegex(ValueError,"unreviewed reference error"):d.prepare(root,6)

if __name__=="__main__":unittest.main()
