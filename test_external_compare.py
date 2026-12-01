"""Independent-export comparison regression fixtures (no real crawler run)."""
import tempfile
import unittest
from pathlib import Path
from experiments.compare_external import compare,csv_rows,sample_file,key,strata_file,MAX_SAMPLE

ROOT="https://fixture.test/"
OTHER=ROOT+"missing"
REDIR=ROOT+"redirect"

def html(url=ROOT,**extra):
    return {"kind":"page","url":url,"http_status":200,"state":"done","reason":"html",
        "observation":{"titles":["Home page"],"descriptions":["Description, one"],"h1":["Heading"],
            "canonical_evidence":[{"source":"html","applicable":True,"issues":[],"target":ROOT}],
            "canonical_header_warnings":[],"robots_evidence":{"meta":{"*":["index, follow"]}},
            "meta_robots":["index, follow"],"x_robots_tag":[],**extra}}

def observation(url=OTHER,status=404):
    return {"kind":"page","url":url,"http_status":status,"state":"done","reason":"http_response","observation":{}}

def export(url=ROOT,**extra):
    return {"address":url,"statuscode":"200","content":"text/html; charset=UTF-8",
            "title1":"Home  page","metadescription1":"Description, one","h11":"Heading",
            "canonicallinkelement1":ROOT,"httpcanonical1":"","metarobots1":"index, follow","xrobotstag1":"",**extra}

def report(tasks,links=()):
    return {"profile":{"rendering":"static"},"rendering":"static_html","tasks":tasks,"links":list(links)}

class ExternalComparisonTests(unittest.TestCase):
    def test_matching_fields_and_explicit_disagreements(self):
        data=report([html(),observation(),observation(REDIR,301)],[
            {"source":REDIR,"target":OTHER,"relation":"redirect","in_scope":True},
            {"source":ROOT,"target":OTHER,"relation":"link","in_scope":True}])
        sf=[export(),export(OTHER,statuscode="410"),export(REDIR,statuscode="301",redirecturl=OTHER)]
        out=compare(data,sf,[ROOT,OTHER,REDIR],[{"type":"Hyperlink","source":ROOT,"destination":OTHER}])
        self.assertEqual(out["population"],{"shared":3})
        self.assertEqual(out["shared_html"],1)
        self.assertEqual(out["field_counts"]["http_status"],{"match":2,"different":1,"unavailable":0,"not_applicable":0})
        self.assertEqual(out["rows"][0]["fields"]["title_first"]["state"],"match")
        self.assertEqual(out["rows"][0]["fields"]["http_canonical_first"]["state"],"match")
        self.assertEqual(out["rows"][2]["fields"]["redirect_target"]["state"],"match")
        self.assertEqual(out["link_pairs"]["matched"],1)
        self.assertEqual(out["link_pairs"]["only_seosled"],[])

    def test_missing_fields_and_unobserved_status_not_matches(self):
        row=export();row.pop("title1");row.pop("httpcanonical1")
        out=compare(report([html(),observation(OTHER,None)]),[row,export(OTHER,statuscode="0")],[ROOT,OTHER])
        self.assertEqual(out["rows"][0]["fields"]["title_first"]["state"],"unavailable")
        self.assertEqual(out["rows"][0]["fields"]["http_canonical_first"]["state"],"unavailable")
        self.assertEqual(out["rows"][1]["fields"]["http_status"]["state"],"unavailable")
        self.assertEqual(out["rows"][1]["fields"]["title_first"]["state"],"unavailable")

    def test_duplicate_and_distinct_url_variants(self):
        other="https://fixture.test:443/"
        result=compare(report([html(),html(other)]),[export(),export("https://FIXTURE.test/"),export(other)],[ROOT,other])
        self.assertEqual(result["population"],{"ambiguous":1,"shared":1})
        self.assertNotEqual(key(ROOT),key(other))
        self.assertNotEqual(key(ROOT+"?a=1&b=2"),key(ROOT+"?b=2&a=1"))

    def test_explicit_rendering_and_canonical_semantics(self):
        r=report([html()]);r["profile"]["rendering"]="javascript"
        with self.assertRaises(ValueError):compare(r,[export()],[ROOT])
        row=html(canonical_evidence=[{"source":"html","applicable":False,"issues":["outside_head"],"target":ROOT}],
            robots_evidence={"meta":{"googlebot":["noindex"]}})
        out=compare(report([row]),[export()],[ROOT])
        self.assertEqual(out["rows"][0]["fields"]["html_canonical_first"]["state"],"unavailable")
        self.assertEqual(out["rows"][0]["fields"]["meta_robots_first"]["state"],"unavailable")

    def test_csv_bom_quoted_content_and_sample_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"internal.csv"
            p.write_text('Address,Status Code,Title 1,Meta Description 1,H1-1\n'+ROOT+',200,"quoted, title","two\nlines",heading\n',encoding="utf-8-sig")
            data=list(csv_rows(p,("address","statuscode")))
            with self.assertRaises(ValueError):list(csv_rows(p,("type",),(("source","from"),("destination","to"))))
            self.assertEqual(data[0]["title1"],"quoted, title")
            self.assertEqual(data[0]["metadescription1"].replace("\r\n","\n"),"two\nlines")
            p.write_text(ROOT+"\n"+OTHER+"\n",encoding="utf-8")
            self.assertEqual(sample_file(p),[ROOT,OTHER])
            p.write_text(ROOT+"\nhttps://other.test/\n",encoding="utf-8")
            with self.assertRaises(ValueError):sample_file(p)
            p.write_text("Address,Status Code\n"+ROOT+"\n",encoding="utf-8")
            with self.assertRaises(ValueError):list(csv_rows(p))

    def test_large_sample_boundary_and_normalized_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.txt"
            urls=[ROOT+"catalog/"+str(i) for i in range(MAX_SAMPLE)]
            p.write_text("\n".join(urls),encoding="utf-8")
            self.assertEqual(sample_file(p),urls)
            p.write_text("\n".join(urls+[ROOT+"one-more"]),encoding="utf-8")
            with self.assertRaises(ValueError):sample_file(p)
            p.write_text(ROOT+"\nhttps://FIXTURE.test/\n",encoding="utf-8")
            with self.assertRaises(ValueError):sample_file(p)

    def test_strata_retains_missing_and_ambiguous_coverage(self):
        missing=ROOT+"missing-external"
        duplicate=ROOT+"duplicate"
        absent=ROOT+"absent-both"
        urls=[ROOT,OTHER,missing,duplicate,absent]
        groups={ROOT:"editorial",OTHER:"catalog",missing:"catalog",duplicate:"editorial",absent:"catalog"}
        out=compare(report([html(),observation(OTHER),html(missing),html(duplicate)]),
                    [export(),export(OTHER,statuscode="410"),export(duplicate),export(duplicate)],urls,strata=groups)
        e=out["strata"]["editorial"];c=out["strata"]["catalog"]
        self.assertEqual(e["population"],{"shared":1,"ambiguous":1})
        self.assertEqual(c["population"],{"shared":1,"only_seosled":1,"neither":1})
        self.assertEqual(e["shared_html"],1)
        self.assertEqual(c["shared_html"],0)
        for field,counts in out["field_counts"].items():
            for state,n in counts.items():
                self.assertEqual(n,e["field_counts"][field][state]+c["field_counts"][field][state])
        with self.assertRaises(ValueError):
            compare(report([html()]),[export()],[ROOT],strata={OTHER:"wrong"})

    def test_strata_file_exact_scope_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"strata.csv"
            for body in (
                f"Address,Stratum\n{ROOT},article\n",
                f"Address,Stratum\n{ROOT},article\n{ROOT},duplicate\n",
                f"Address,Stratum\n{ROOT},article\n{OTHER},\n",
                f"Address,Stratum\n{ROOT},article\n{OTHER},catalog\nhttps://other.test/,foreign\n",
            ):
                p.write_text(body,encoding="utf-8")
                with self.subTest(body=body),self.assertRaises(ValueError):strata_file(p,[ROOT,OTHER])
            p.write_text(f"Address,Stratum\n{ROOT},article\n{OTHER},catalog\n",encoding="utf-8-sig")
            self.assertEqual(strata_file(p,[ROOT,OTHER]),{ROOT:"article",OTHER:"catalog"})

    def test_csv_budget_enforced_before_parse(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"input.csv"
            p.write_text("Address,Status Code\n"+ROOT+",200\n",encoding="utf-8")
            with self.assertRaises(ValueError):list(csv_rows(p,max_bytes=1))
            self.assertEqual(len(list(csv_rows(p,max_bytes=1024))),1)
