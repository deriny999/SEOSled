"""A stopped acquisition can yield an offline prefix, never a complete batch."""
from contextlib import redirect_stdout
import importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from crawler import Response
from experiments import agenty_scale_capture as cap
from experiments import agenty_scale_review as rev
from experiments import agenty_scale_halt_review as halt
from experiments.agenty_capture import BASE,ROBOTS,digest
from test_agenty_scale import ASSET,JS,ROBOTS_BODY,body

AVAILABLE=all(importlib.util.find_spec(x) for x in ("lxml","protego","httpx"))


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class HaltReceiptTests(unittest.TestCase):
    def test_read_timeout_prefix_is_read_only_and_unresolved_not_replayed(self):
        import httpx
        plan={"assets":{ASSET:{"kind":"script","bytes":len(JS),"sha256":digest(JS)}},
              "batches":cap.sample_plan()}
        p={ROBOTS:Response(200,ROBOTS_BODY,{"content-type":"text/plain"})}
        pages=[r["url"] for r in plan["batches"][0]]
        seen=[];real=httpx.Client
        def factory(**kw):
            def handle(req):
                u=str(req.url);seen.append(u)
                if u==ROBOTS:return httpx.Response(200,content=ROBOTS_BODY,headers={"content-type":"text/plain"})
                if u==ASSET:return httpx.Response(200,content=JS,headers={"content-type":"text/javascript"})
                if u in pages[:6]:return httpx.Response(200,content=body(int(u.rsplit("/",1)[1])),headers={"content-type":"text/html"})
                if u==pages[6]:raise httpx.ReadTimeout("The read operation timed out",request=req)
                raise AssertionError("unexpected continuation")
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            out=Path(tmp)/"capture"
            with patch.object(cap,"fixed_plan",return_value=plan),patch.object(cap,"load",return_value=(p,[],{})),patch.object(httpx,"Client",side_effect=factory),patch.object(cap.time,"sleep",return_value=None):
                with self.assertRaises(SystemExit):cap.capture(Path(tmp),out,1)
            self.assertEqual(seen,[ROBOTS,ASSET,ROBOTS,*pages[:7]])
            raw=(out/"batch-01"/"manifest.json").read_bytes()
            state=(out/"state.json").read_bytes()
            with patch.object(rev,"fixed_plan",return_value=plan),patch.object(halt,"load_pilot",return_value=(p,[],{})):
                records,got,assets,m,lineage=halt.load_halt(out,Path(tmp))
                self.assertEqual(got,pages[:6])
                self.assertNotIn(pages[6],records)
                self.assertEqual(lineage["never_attempted_pages"],193)
                self.assertEqual(lineage["unresolved_attempts"],1)
                self.assertFalse(lineage["live_resume_authorized"])
                self.assertFalse(m["complete"])
                self.assertEqual((out/"batch-01"/"manifest.json").read_bytes(),raw)
                self.assertEqual((out/"state.json").read_bytes(),state)
                self.assertEqual(len(seen),10)
                # Altering a witness must not be accepted by the adapter.
                m["witnesses"][pages[0]]["id"]=999
                (out/"batch-01"/"manifest.json").write_text(json.dumps(m))
                with self.assertRaisesRegex(ValueError,"observed product receipt"):halt.load_halt(out,Path(tmp))


if __name__=="__main__":unittest.main()
