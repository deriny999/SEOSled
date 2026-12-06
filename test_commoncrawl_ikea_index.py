"""Offline controls for the static Common Crawl index selection."""
import gzip
import json
import unittest
from experiments import commoncrawl_ikea_index as i
from experiments import commoncrawl_ikea_blocks as b
from experiments import agenty_dev29_locale_diagnostic as locale

class IndexContracts(unittest.TestCase):
    def test_cluster_row_and_predecessor(self):
        row=i.row(b"com,ikea)/us/en/ 20251012000000\tcdx-00084.gz\t100\t50\t5\n")
        self.assertEqual((row["filename"],row["offset"],row["length"],row["number"]),("cdx-00084.gz",100,50,5))
        self.assertTrue(i.intersect(row,"com,ikea)/us/en/cat/abc 20251012000000","com,ikea)/us/en/cat/"))
        self.assertFalse(i.intersect(row,"com,ikea)/us/en/abc","com,ikea)/us/en/cat/"))
        with self.assertRaises(ValueError):i.row(b"com,ikea)/ 20251012000000\t../a.gz\t0\t1\t1\n")
    def test_block_first_key_and_order(self):
        key="com,ikea)/us/en/p/abc/"
        ts="20251012000000"
        first=key+" "+ts
        raw=gzip.compress((first+" "+json.dumps({"url":"https://www.ikea.com/us/en/p/abc/"})+"\n").encode())
        self.assertEqual(len(b.parse_block(raw,{"key":first})),1)
        with self.assertRaisesRegex(ValueError,"first key"):b.parse_block(raw,{"key":"wrong"})
        with self.assertRaises(ValueError):b.inflate(raw+raw)
    def test_only_exact_safe_public_merchant_candidate_shape(self):
        v={"url":"https://www.ikea.com/us/en/cat/chairs-123/?page=2","status":"200",
           "mime-detected":"text/html","filename":"crawl-data/CC-MAIN-2025-43/segments/123.1/warc/CC-MAIN-20251012000000-20251012001000-00000.warc.gz",
           "offset":"100","length":"200","digest":"A"*32}
        self.assertEqual(b.candidate(v,"20251012000000")["query_names"],["page"])
        for url in ("https://www.ikea.com/us/en/cat/chairs-123/?gclid=abc",
                    "https://www.ikea.com/us/en/cart/",
                    "https://evil.test/us/en/p/abc/",
                    "https://www.ikea.com/us/en/p/abc/#fragment"):
            self.assertIsNone(b.candidate(dict(v,url=url),"20251012000000"))
        self.assertIsNone(b.candidate(dict(v,truncated="length"),"20251012000000"))
        self.assertIsNone(b.candidate(dict(v,filename="../a"),"20251012000000"))
        self.assertIsNone(b.candidate(dict(v,length="0"),"20251012000000"))
    def test_locale_selection_preserves_each_stock_stratum(self):
        v={"u3":{"category":"A","in_stock":True},"u1":{"category":"A","in_stock":True},
           "u2":{"category":"A","in_stock":False},"u4":{"category":"B","in_stock":True}}
        self.assertEqual(locale.select(v),["u2","u1","u4"])

if __name__=="__main__":unittest.main()
