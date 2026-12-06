"""Offline controls for exact WARC member identity and archive cohort bounds."""
from copy import deepcopy
import gzip
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import commoncrawl_ikea_warc as w
from experiments import commoncrawl_ikea_cohort01 as c
from experiments import commoncrawl_ikea_variant_review as v
from experiments.commoncrawl_range_control import sha1_b32

def fixture(body=b"<html><title>Product</title></html>",*,target="https://www.ikea.com/us/en/p/test-12345678/",extra=b"",bad_digest=False):
    block=b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: "+str(len(body)).encode()+b"\r\n\r\n"+body
    checksum=sha1_b32(body)
    headers=[b"WARC/1.1",b"WARC-Type: response",b"WARC-Target-URI: "+target.encode(),b"WARC-Date: 2025-10-09T06:07:55Z",
             b"Content-Type: application/http; msgtype=response",b"Content-Length: "+str(len(block)).encode(),
             b"WARC-Block-Digest: sha1:"+sha1_b32(block).encode(),
             b"WARC-Payload-Digest: sha1:"+(("A"*32) if bad_digest else checksum).encode()]
    raw=gzip.compress(b"\r\n".join(headers)+b"\r\n"+extra+b"\r\n"+block+b"\r\n\r\n")
    return raw,{"url":target,"timestamp":"20251009060755","length":len(raw),"payload_digest":checksum}

class ArchiveContracts(unittest.TestCase):
    def test_warc_identity_checks_block_and_payload(self):
        raw,row=fixture()
        headers,body,stamp=w.parse_member(raw,row)
        self.assertEqual(body,b"<html><title>Product</title></html>")
        self.assertEqual(headers["content-type"],("text/html; charset=utf-8",))
        self.assertEqual(stamp,"2025-10-09T06:07:55Z")
        for candidate in (dict(row,url=row["url"]+"other"),dict(row,timestamp="20251009060756"),
                          dict(row,payload_digest="A"*32),dict(row,length=row["length"]-1)):
            with self.assertRaises(ValueError):w.parse_member(raw,candidate)
        bad,r=fixture(bad_digest=True)
        with self.assertRaisesRegex(ValueError,"payload digest"):w.parse_member(bad,r)
        bad,r=fixture(extra=b"WARC-Truncated: length\r\n")
        with self.assertRaisesRegex(ValueError,"complete archived"):w.parse_member(bad,r)
        with self.assertRaisesRegex(ValueError,"single bounded"):w.parse_member(raw+raw,dict(row,length=len(raw)*2))
    def test_archive_http_range_and_rate_limit(self):
        r={"offset":123,"length":50}
        h={"content-range":"bytes 123-172/1000","content-length":"50"}
        w.range_identity(206,h,r)
        for status,headers in ((200,h),(206,dict(h,**{"retry-after":"1"})),(206,dict(h,**{"content-length":"49"})),
                               (206,dict(h,**{"content-range":"bytes 0-49/1000"}))):
            with self.assertRaises(ValueError):w.range_identity(status,headers,r)
    def test_stratified_partition_is_fixed_disjoint_and_complete(self):
        rows=[{"url":f"cat/{i:03d}","kind":"category","query_names":[]} for i in range(115)]
        rows += [{"url":f"query/{i}","kind":"category","query_names":["page"]} for i in range(3)]
        rows += [{"url":f"product/{i:03d}","kind":"product","query_names":[]} for i in range(606)]
        pilot=w.select_pilot(rows);parts=c.partition(rows,pilot)
        self.assertEqual(len(pilot),12);self.assertEqual([len(x) for x in parts],[238,237,237])
        self.assertEqual(len({r["url"] for r in pilot+[r for p in parts for r in p]}),724)
        self.assertEqual(parts,c.partition(list(reversed(rows)),pilot))
    def test_existing_cohort_refused_without_request(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/c.EXPANDED).mkdir()
            with patch.object(c,"plan",return_value={}),patch.object(w,"_capture_plan") as f:
                with self.assertRaisesRegex(ValueError,"already attempted"):c.capture(root)
                f.assert_not_called()
    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional lxml")
    def test_positive_variant_occurrences_not_guessed_from_filter_ui(self):
        u="https://www.ikea.com/us/en/p/item-12345678/"
        b=(f'<a class="plp-product-variant__link" href="{u}">a</a>'
           f'<section class="pip-product-variation-section"><a href="{u}">b</a></section>'
           '<a class="plp-product-variant__link" href="/relative">c</a>'
           '<div class="plp-filter-bar__options"><button>Sort</button></div>').encode()
        counts,unsupported,bars,links=v.variant_witness(b)
        self.assertEqual(counts,{("listing_variant",u):1,("product_variant",u):1})
        self.assertEqual(unsupported,{"listing_variant":1});self.assertEqual((bars,links),(1,0))
    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional lxml")
    def test_literal_sku_and_itemlist_relationships(self):
        u="https://www.ikea.com/us/en/p/item-s12345678/"
        def body(value,extra=""):
            return ('<script type="application/ld+json">'+json.dumps(value)+'</script>'+extra).encode()
        item={"@type":"Product","url":u,"sku":"123.456.78","mpn":"123.456.78","offers":{"@type":"Offer"}}
        c,_=v.product_list_witness(u,body(item),"product")
        self.assertEqual(c["product_sku_path_matches"],1)
        c,_=v.product_list_witness(u,body(dict(item,sku="123.456.79")),"product")
        self.assertEqual(c["product_sku_path_matches"],0)
        cat="https://www.ikea.com/us/en/cat/test-123/?page=2"
        obj={"@type":"ItemList","url":cat.split("?")[0],"numberOfItems":1,
             "itemListElement":[{"position":1,"url":u}]}
        c,links=v.product_list_witness(cat,body(obj,f'<a href="{u}">item</a><a href="{u}">item2</a>'),"category")
        self.assertEqual(c["itemlist_url_self"],0)
        self.assertEqual(c["itemlist_url_query_free"],1)
        self.assertEqual(c["itemlist_product_rows_with_html_anchor"],1)
        self.assertEqual(links,{u:2})
        c,links=v.product_list_witness(cat,body(obj),"category")
        self.assertEqual(c["itemlist_product_rows_without_html_anchor"],1)
        self.assertEqual(links,{})
if __name__=="__main__":unittest.main()
