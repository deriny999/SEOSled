"""Cross-pass dependency scheduling contracts for the production renderer."""
from collections import Counter
import unittest
from unittest.mock import patch
from crawler import Response
import render_check as rc

SITE="https://fixture.test/"
APP=SITE+"app.js"
DYNAMIC=[SITE+f"dynamic-{i}.js" for i in range(3)]
FONTS=[SITE+f"font-{i}.woff2" for i in range(39)]
def resource(url,kind="script"):
    return {"url":url,"type":kind,"phase":"rendered"}
class Policy:
    def __init__(self):self.blocked={SITE+"private.js"}
    def can_fetch(self,url):return url not in self.blocked
class Budget:
    def __init__(self):self.calls=[];self.responses={}
    def remaining(self):return 10
    def get(self,kind,url):
        self.calls.append((kind,url))
        return self.responses.get(url,Response(200,b"void 0;",{"content-type":"application/javascript"}) if url==APP or url in DYNAMIC else Response(404)),""
def result(candidates,html="<title>Ready</title>",url=SITE):
    return {"capture":{"reason":"captured","final_url":url},"rendered_html":html,
            "discovered_resources":candidates,"errors":[],"blocked_resources":[],"events_truncated":False},""
def loaded(p):return {x["url"] for x in p["assets"]}
def run(browser,*,budget=None,policy=None,full=True):
    b=budget or Budget()
    output=rc._render_with_assets({"document":{"url":SITE},"full_crawl":full},policy or Policy(),b,browser_call=browser)
    return output,b
def index(rows):return {r["url"]:r for r in rows}

class CrossPassPriorityTests(unittest.TestCase):
    def assert_terminal(self,output):
        _,_,rows,denied,_,passes=output
        self.assertLessEqual(len(rows),rc.MAX_EVENTS)
        self.assertEqual(len(rows),len({(r["url"],r["type"]) for r in rows}))
        self.assertTrue(all(r["status"] in {"fetched","blocked"} for r in rows))
        self.assertEqual(Counter((r["url"],r["type"],r["reason"]) for r in rows if r["status"]=="blocked"),
                         Counter((r["url"],r["type"],r["reason"]) for r in denied))
        self.assertLessEqual(passes,rc.MAX_REPLAY_PASSES)
    def test_dynamic_scripts_survive_first_wave_media(self):
        def browser(p,_):
            scripts=[APP] if APP not in loaded(p) else DYNAMIC
            return result([resource(u) for u in scripts+[SITE+"private.js","https://elsewhere.test/other.js"]]+
                          [resource(u,"font") for u in FONTS],"<title>Ready</title>" if set(DYNAMIC)<=loaded(p) else "<title></title>")
        output,b=run(browser)
        self.assertEqual(output[0]["rendered_html"],"<title>Ready</title>")
        self.assertEqual(len(b.calls),40)
        self.assertEqual([u for _,u in b.calls[:4]],[APP,*DYNAMIC])
        self.assertNotIn(SITE+"private.js",[u for _,u in b.calls])
        self.assertNotIn("https://elsewhere.test/other.js",[u for _,u in b.calls])
        self.assertEqual({r["first_seen_pass"] for r in output[2] if r["type"]=="font"},{1})
        self.assert_terminal(output)
    def test_stale_media_never_fetched_but_reported(self):
        gone=FONTS[0];stay=FONTS[1]
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(gone,"font"),resource(stay,"font")])
            return result([resource(stay,"font"),resource(stay,"font")])
        output,b=run(browser)
        self.assertEqual([u for _,u in b.calls],[APP,stay])
        self.assertEqual(index(output[2])[gone]["reason"],"dependency_not_rediscovered")
        self.assertEqual(index(output[2])[stay]["first_seen_pass"],1)
        self.assert_terminal(output)
    def test_pending_can_reappear_after_intermediate_absence(self):
        font=FONTS[0];d=DYNAMIC[0]
        def browser(p,_):
            a=loaded(p)
            if not a:return result([resource(APP),resource(font,"font")])
            if d not in a:return result([resource(d)])
            return result([resource(font,"font")])
        output,b=run(browser)
        self.assertEqual([u for _,u in b.calls],[APP,d,font])
        self.assertEqual(index(output[2])[font]["first_seen_pass"],1)
        self.assert_terminal(output)
    def test_policy_rechecked_for_rediscovered_media(self):
        policy=Policy();font=FONTS[0]
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(font,"font")])
            policy.blocked.add(font);return result([resource(font,"font")])
        output,b=run(browser,policy=policy)
        self.assertEqual([u for _,u in b.calls],[APP])
        self.assertEqual(index(output[2])[font]["reason"],"robots")
        self.assert_terminal(output)
    def test_worker_failure_terminalizes_pending(self):
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(FONTS[0],"font")])
            return None,"browser_timeout"
        output,b=run(browser)
        self.assertEqual(output[1],"")
        self.assertEqual(output[0]["replay_recovery"]["reason"],"browser_timeout")
        self.assertEqual(index(output[2])[FONTS[0]]["reason"],"replay_interrupted")
        self.assertEqual(len(b.calls),1)
        self.assert_terminal(output)
    def test_explicit_moved_document_never_recovers_or_fetches_pending(self):
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(FONTS[0],"font")])
            return result([resource(FONTS[0],"font")],url=SITE+"moved")
        output,b=run(browser)
        self.assertEqual(output[0]["capture"]["final_url"],SITE+"moved")
        self.assertNotIn("replay_recovery",output[0])
        self.assertEqual(index(output[2])[FONTS[0]]["reason"],"replay_interrupted")
        self.assertEqual(len(b.calls),1)
        self.assert_terminal(output)
    def test_unverified_pass_never_fetches_pending(self):
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(FONTS[0],"font")])
            value,_=result([resource(FONTS[0],"font")])
            del value["capture"]
            return value,""
        output,b=run(browser)
        self.assertNotIn("capture",output[0])
        self.assertEqual(len(b.calls),1)
        self.assertEqual(index(output[2])[FONTS[0]]["reason"],"replay_interrupted")
        self.assert_terminal(output)
    def test_browser_exception_retains_pending_evidence(self):
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(FONTS[0],"font")])
            raise RuntimeError("fixture")
        output,b=run(browser)
        self.assertIsNone(output[0])
        self.assertEqual(output[1],"browser_error:RuntimeError")
        self.assertEqual(index(output[2])[FONTS[0]]["reason"],"replay_interrupted")
        self.assert_terminal(output)
    def test_budget_exception_retains_pending_and_current_evidence(self):
        class BrokenBudget(Budget):
            def get(self,kind,url):
                if url==DYNAMIC[0]:raise RuntimeError("fixture")
                return super().get(kind,url)
        def browser(p,_):
            if not loaded(p):return result([resource(APP),resource(FONTS[0],"font")])
            return result([resource(DYNAMIC[0]),resource(FONTS[0],"font")])
        output,b=run(browser,budget=BrokenBudget())
        self.assertIsNone(output[0])
        self.assertEqual(output[1],"browser_error:RuntimeError")
        self.assertEqual(index(output[2])[DYNAMIC[0]]["reason"],"dependency_interrupted")
        self.assertEqual(index(output[2])[FONTS[0]]["reason"],"replay_interrupted")
        self.assert_terminal(output)
    def test_shared_event_cap_includes_pending(self):
        def browser(p,_):
            if not loaded(p):return result([resource(APP),*[resource(u,"font") for u in FONTS]])
            return result([resource(DYNAMIC[0]),*[resource(u,"font") for u in FONTS]])
        with patch.object(rc,"MAX_EVENTS",3):
            output,b=run(browser)
            self.assertTrue(output[4])
            self.assertEqual(len(output[2]),3)
            self.assertNotIn(DYNAMIC[0],[u for _,u in b.calls])
            self.assert_terminal(output)
    def test_last_usable_pass_does_not_defer_media(self):
        font=FONTS[0];b=Budget()
        chain=[SITE+f"chain-{i}.js" for i in range(rc.MAX_REPLAY_PASSES)]
        for u in chain:b.responses[u]=Response(200,b"void 0;",{"content-type":"application/javascript"})
        def browser(p,_):
            i=len(loaded(p))
            return result([resource(chain[min(i,len(chain)-1)]),resource(font,"font")])
        output,b=run(browser,budget=b)
        self.assertIn(font,[u for _,u in b.calls])
        self.assertEqual(output[5],rc.MAX_REPLAY_PASSES)
        self.assertEqual(index(output[2])[chain[-1]]["reason"],"replay_limit")
        self.assert_terminal(output)
    def test_failed_critical_fetch_does_not_delay_media(self):
        b=Budget();b.responses[APP]=Response(404)
        output,b=run(lambda p,_:result([resource(APP),resource(FONTS[0],"font")]),budget=b)
        self.assertEqual([u for _,u in b.calls],[APP,FONTS[0]])
        self.assertEqual(output[5],1);self.assert_terminal(output)
    def test_non_full_order_and_limits_unchanged(self):
        def browser(p,_):return result([resource(FONTS[0],"font"),resource(APP)])
        output,b=run(browser,full=False)
        self.assertEqual([u for _,u in b.calls],[FONTS[0],APP])
        self.assert_terminal(output)

if __name__=="__main__":unittest.main()
