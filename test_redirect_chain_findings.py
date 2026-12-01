"""Redirect findings must cover direct List URLs, not just inbound link groups."""
from __future__ import annotations
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest

from audit import audit_report, redirect_outcomes
from crawler import Crawl, Profile, Response
from crawl_runner import run_crawl
from findings import collect, compare_findings, FAIL, PASS, UNKNOWN, NA

BASE = "https://fixture.test/"
HTML = {"content-type": "text/html"}
RULE = "http.redirect_chain"


def task(code, *, state="done", reason=None):
    return {"kind": "page", "state": state, "http_status": code,
            "reason": reason or ("redirect" if code in (301,302,303,307,308) else "html"),
            "observation": {}}


def edge(a,b,**kw):
    return {"source":BASE+a,"target":BASE+b,"relation":"redirect","source_kind":"page",**kw}


class RedirectFindingTests(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name);self.seq=0

    def replay(self,routes,entries,**kwargs):
        self.seq+=1
        calls=[]
        def fetch(claim,**kw):
            calls.append(claim.url)
            if claim.kind=="robots":return Response(404)
            if claim.url not in routes:raise AssertionError("unexpected request: "+claim.url)
            return routes[claim.url]
        with Crawl(self.root/f"{self.seq}.sqlite",Profile(BASE,mode="list",
                entry_urls=tuple(BASE+x for x in entries),request_interval=0,max_attempts=1,
                max_discovered=100,**kwargs)) as crawl:
            r=run_crawl(crawl,fetch,max_requests=110,deadline=monotonic()+10)
            report=crawl.report()
            self.assertIsNone(r.stop_reason)
            self.assertEqual(crawl.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
        return report,calls

    def rules(self,report):
        return {r["url"]:r for r in collect(report,audit_report(report,profile="quick")).values()
                if r["rule_id"]==RULE}

    def test_direct_list_cycle_error_target_and_external(self):
        routes={BASE+"a":Response(301,headers={"location":"/b"}),
                BASE+"b":Response(302,headers={"location":"/a"}),
                BASE+"c":Response(302,headers={"location":"/gone"}),
                BASE+"gone":Response(404),
                BASE+"d":Response(301,headers={"location":"https://external.test/"}),
                BASE+"good":Response(308,headers={"location":"/ok"}),
                BASE+"ok":Response(200,b"<title>OK</title>",HTML)}
        report,calls=self.replay(routes,("a","c","d","good"))
        self.assertEqual(audit_report(report,profile="quick")["links"]["redirects"],[])
        r=self.rules(report)
        for url in ("a","b"):
            self.assertEqual(r[BASE+url]["status"],FAIL)
            self.assertEqual(r[BASE+url]["evidence"]["loop_at"],BASE+url)
            self.assertEqual(r[BASE+url]["evidence"]["loop_length"],2)
        self.assertEqual(r[BASE+"a"]["group_id"],r[BASE+"b"]["group_id"])
        self.assertEqual(r[BASE+"c"]["status"],FAIL)
        self.assertEqual(r[BASE+"c"]["evidence"]["final_http_status"],404)
        self.assertEqual(r[BASE+"d"]["status"],UNKNOWN)
        self.assertNotIn("https://external.test/",calls)
        self.assertEqual(r[BASE+"good"]["status"],PASS)
        self.assertEqual(r[BASE+"good"]["evidence"]["final_url"],BASE+"ok")

    def test_loop_tail_and_self_loop_have_exact_entry(self):
        pages={BASE+x:task(301) for x in ("tail","tail2","a","b","c","self")}
        edges=[edge("tail","tail2"),edge("tail2","b"),edge("a","b"),edge("b","c"),
               edge("c","a"),edge("self","self")]
        result=redirect_outcomes(pages,edges)
        for x in ("a","b","c"):
            self.assertEqual(result[BASE+x]["loop_at"],BASE+x)
            self.assertEqual(result[BASE+x]["observed_redirects"],3)
        self.assertEqual(result[BASE+"tail"]["loop_at"],BASE+"b")
        self.assertEqual(result[BASE+"tail"]["observed_redirects"],5)
        self.assertEqual(result[BASE+"self"]["loop_length"],1)

    def test_invalid_ambiguous_legacy_and_unobserved(self):
        pages={BASE+"invalid":task(301,state="failed",reason="redirect_invalid_location"),
               BASE+"ambiguous":task(302),BASE+"legacy":task(301),BASE+"blocked":task(302),
               BASE+"pending":task(None,state="pending",reason=""),
               BASE+"out":task(301),BASE+"same":task(200)}
        edges=[edge("ambiguous","same"),edge("ambiguous","pending"),
               edge("blocked","pending"),edge("out","same",in_scope=False)]
        result=redirect_outcomes(pages,edges)
        expected={"invalid":"invalid_location","ambiguous":"ambiguous_location",
                  "legacy":"unobserved_location","blocked":"unobserved","out":"unobserved"}
        self.assertEqual({k:result[BASE+k]["outcome"] for k in expected},expected)
        self.assertEqual(result[BASE+"blocked"]["unobserved_state"],"pending")
        self.assertEqual(result[BASE+"out"]["unobserved_reason"],"outside_origin_scope")

    def test_historical_resolution_requires_observed_success(self):
        bad,_=self.replay({BASE+"a":Response(301,headers={"location":"/a"})},("a",))
        old=collect(bad,audit_report(bad,profile="quick"));row=self.rules(bad)[BASE+"a"]
        good,_=self.replay({BASE+"a":Response(200,b"<title>OK</title>",HTML)},("a",))
        blocked,_=self.replay({BASE+"a":Response(301,headers={"location":"https://external.test/"})},("a",))
        direct_error,_=self.replay({BASE+"a":Response(404)},("a",))
        for report,want in ((good,"resolved"),(blocked,"not_rechecked"),(direct_error,"not_rechecked")):
            new=collect(report,audit_report(report,profile="quick"))
            delta=compare_findings(bad,report,old,new)
            self.assertEqual(next(x for x in delta["items"] if x["id"]==row["id"])["status"],want)

    def test_graph_matches_independent_walk_with_mixed_outcomes(self):
        rng=random.Random(31);n=300
        pages={BASE+str(i):task(302) for i in range(n)}
        pages[BASE+"ok"]=task(200);pages[BASE+"gone"]=task(404)
        targets={}
        for i in range(n):
            targets[str(i)]=rng.choice([str(x) for x in range(n)]+["ok","gone","unknown"])
        edges=[edge(a,b) for a,b in targets.items()]
        result=redirect_outcomes(pages,edges)
        # Separate straightforward graph walk, no production memoization.
        for start in targets:
            current=start;visited=[]
            while current in targets and current not in visited:
                visited.append(current);current=targets[current]
            row=result[BASE+start]
            self.assertEqual(row["observed_redirects"],len(visited))
            if current in visited:
                self.assertEqual(row["outcome"],"loop")
                self.assertEqual(row["loop_at"],BASE+current)
                self.assertEqual(row["loop_length"],len(visited)-visited.index(current))
            elif current=="unknown":
                self.assertEqual(row["outcome"],"unobserved")
            else:
                self.assertEqual(row["outcome"],"final_http")
                self.assertEqual(row["final_http_status"],200 if current=="ok" else 404)

    def test_long_graph_compact_exact_count(self):
        n=5000
        pages={BASE+str(i):task(301) for i in range(n)}
        pages[BASE+"end"]=task(200)
        links=[edge(str(i),str(i+1) if i+1<n else "end") for i in range(n)]
        result=redirect_outcomes(pages,links)
        self.assertEqual(len(result),n)
        self.assertEqual(result[BASE+"0"]["observed_redirects"],n)
        self.assertEqual(result[BASE+"0"]["final_http_status"],200)
        self.assertTrue(all("chain" not in v for v in result.values()))
        self.assertLess(len(json.dumps(result)),2_000_000)


if __name__=="__main__":unittest.main()
