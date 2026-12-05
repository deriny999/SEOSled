"""Continuation contracts: a reviewed halt never authorizes retries."""
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
import importlib.util,io,json
from unittest.mock import patch

from experiments import agenty_scale_continuation as c
from experiments.agenty_scale_capture import sample_plan
from experiments.agenty_capture import BASE,ROBOTS,digest
from experiments import agenty_scale_capture as cap
from crawler import Response
from test_agenty_scale import ASSET,JS,ROBOTS_BODY,body


class ContinuationTests(unittest.TestCase):
    def fixture(self):
        plan={"source_revision":"fixture","pilot_sha256":"fixture","assets":{},"batches":sample_plan()}
        first=plan["batches"][4]
        observed=[r["url"] for r in first[:6]]
        lineage={"capture_state_sha256":c.REVIEWED_STATE,"halt_manifest_sha256":c.REVIEWED_HALT,
                 "halted_batch":5,"unresolved_url":first[6]["url"],"never_attempted_pages":113}
        return plan,observed,lineage

    def test_remaining_excludes_all_prior_attempts(self):
        p,o,l=self.fixture()
        with patch.object(c,"load_halt",return_value=({},o,{},None,l)),patch.object(c,"completed",return_value=(p,{})):
            result=c.continuation_plan(Path("original"),Path("pilot"))
        rows=[r["url"] for b in result["batches"] for r in b]
        old=[r["url"] for b in p["batches"][:4] for r in b]+o+[l["unresolved_url"]]
        self.assertEqual([len(b) for b in result["batches"]],[13,20,20,20,20,20])
        self.assertEqual(len(set(rows)),113)
        self.assertFalse(set(rows)&set(old))
        self.assertEqual(set(rows)|set(old),{r["url"] for b in p["batches"] for r in b})

    def test_unreviewed_halt_rejected_before_capture(self):
        p,o,l=self.fixture()
        l["capture_state_sha256"]="changed"
        with patch.object(c,"load_halt",return_value=({},o,{},None,l)),patch.object(c,"completed",return_value=(p,{})),patch.object(c,"_capture_plan") as collect:
            with self.assertRaisesRegex(ValueError,"specifically reviewed"):
                c.capture_remaining(Path("original"),Path("pilot"),Path("out"),6)
            collect.assert_not_called()

    def test_collect_uses_new_scope_and_stricter_interval(self):
        p,o,l=self.fixture()
        with patch.object(c,"load_halt",return_value=({},o,{},None,l)),patch.object(c,"completed",return_value=(p,{})),patch.object(c,"_capture_plan") as collect:
            c.capture_remaining(Path("original"),Path("pilot"),Path("out"),6)
        args,kw=collect.call_args
        self.assertEqual(args[:2],(Path("pilot"),Path("out")))
        self.assertEqual(args[2]["sample"],113)
        self.assertEqual(args[3],6)
        self.assertEqual(kw,{"minimum_interval":5.0})

    @unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("lxml","protego","httpx")),
                         "optional independent research dependencies")
    def test_completed_separate_phase_and_tamper(self):
        import httpx
        p,o,l=self.fixture()
        p["assets"]={ASSET:{"kind":"script","bytes":len(JS),"sha256":digest(JS)}}
        pilot_records={ROBOTS:Response(200,ROBOTS_BODY,{"content-type":"text/plain"})}
        remaining=p["batches"][4][7:]
        allowed=[r["url"] for r in remaining]
        seen=[];real=httpx.Client
        def factory(**kw):
            self.assertFalse(kw["follow_redirects"])
            self.assertFalse(kw["trust_env"])
            def handle(req):
                u=str(req.url);seen.append(u)
                if u==ROBOTS:return httpx.Response(200,content=ROBOTS_BODY,headers={"content-type":"text/plain"})
                if u==ASSET:return httpx.Response(200,content=JS,headers={"content-type":"text/javascript"})
                if u in allowed:return httpx.Response(200,content=body(int(u.rsplit("/",1)[1])),headers={"content-type":"text/html"})
                raise AssertionError("out-of-plan request")
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            out=Path(tmp)/"separate"
            with patch.object(c,"load_halt",return_value=({},o,{},None,l)),patch.object(c,"completed",return_value=(p,{})),patch.object(cap,"load",return_value=(pilot_records,[],{})),patch.object(c,"load_pilot",return_value=(pilot_records,[],{})),patch.object(httpx,"Client",side_effect=factory),patch.object(cap.time,"sleep",return_value=None):
                c.capture_remaining(Path("original"),Path("pilot"),out,1)
                self.assertEqual(seen,[ROBOTS,ASSET,ROBOTS,*allowed])
                self.assertNotIn(l["unresolved_url"],seen)
                records,got,assets,m,lineage=c.load_remaining(Path("original"),Path("pilot"),out,1)
                self.assertEqual(got,allowed)
                self.assertEqual(m["interval"],5.0)
                self.assertEqual(len(m["witnesses"]),13)
                self.assertFalse(json.loads((out/"state.json").read_bytes())["complete"])
                f=out/"batch-01"/m["responses"][1]["body"]
                f.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError,"response integrity"):
                    c.load_remaining(Path("original"),Path("pilot"),out,1)


if __name__=="__main__":unittest.main()
