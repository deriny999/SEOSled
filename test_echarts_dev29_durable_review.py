"""Durable projection controls for the full offline ECharts review."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from experiments import echarts_dev29_durable_review as r

class DurableMatrixTests(unittest.TestCase):
    def test_link_container_and_null_context(self):
        base=("page","https://example.test/",0,"link","/x","https://example.test/x",1)
        plain={"source_kind":base[0],"source":base[1],"relation":base[3],"raw":base[4],"target":base[5],"in_scope":True}
        self.assertEqual(r.stored_link((*base,None,None)),r.snapshot_link(dict(plain,context=None)))
        self.assertEqual(r.stored_link((*base,'{"anchor":"x"}',"main")),r.snapshot_link(dict(plain,context={"anchor":"x","container":"main"})))
        self.assertNotEqual(r.stored_link((*base,'{"anchor":"x"}',"main")),r.snapshot_link(dict(plain,context={"anchor":"x","container":"nav"})))
    def test_reconcile_rejects_missing_or_mismatched_evidence(self):
        u="https://example.test/";robots=u+"robots.txt"
        info={"status":"complete","capture":{"reason":"captured","final_url":u},
              "requests":[],"replay_passes":1,"discoveries":[],"denied":[]}
        t={"kind":"page","url":u,"state":"done","observation":{"rendering":info}}
        rt={"kind":"robots","url":robots,"state":"done","observation":{}}
        def attempt(kind,url):
            return {"kind":kind,"url":url,"number":1,"http_status":200,"reason":"fixture","error":"","failure_stage":None}
        attempts=[attempt("page",u),attempt("robots",robots)]
        projection=[tuple(a[k] for k in ("kind","url","number","http_status","reason","error","failure_stage")) for a in attempts]
        report={"tasks":[t,rt],"links":[],"attempts":attempts}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);p=root/"snapshot.json"
            def save():p.write_text(json.dumps(report),encoding="utf-8")
            save()
            with patch.object(r,"projection",return_value=([t,rt],[],projection)),patch.object(r,"render_reservations",return_value=0):
                self.assertEqual(r.reconcile_batch(root,[u]),{"tasks":2,"edges":0,"attempts":2,"render_reservations":0})
                with self.assertRaisesRegex(ValueError,"terminal population"):r.reconcile_batch(root,[u+"extra"])
                info["discoveries"]=[{"url":u+"a.js","type":"script","status":"deferred","reason":""}];save()
                with self.assertRaisesRegex(ValueError,"terminal dependency"):r.reconcile_batch(root,[u])
                info["discoveries"]=[];report["attempts"]=attempts[:-1];save()
                with self.assertRaisesRegex(ValueError,"attempt projection"):r.reconcile_batch(root,[u])
if __name__=="__main__":unittest.main()
