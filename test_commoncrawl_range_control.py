"""Strict WARC range-control contract tests."""
import gzip
import unittest
from experiments import commoncrawl_range_control as c

class RangeTests(unittest.TestCase):
    def test_exact_http_range_only(self):
        h={"content-range":f"bytes {c.OFFSET}-{c.OFFSET+c.LENGTH-1}/999999999"}
        c.range_identity(206,h,c.LENGTH)
        for status,headers,n in ((200,h,c.LENGTH),(206,h,c.LENGTH-1),
            (206,dict(h,**{"content-encoding":"gzip"}),c.LENGTH),
            (206,{"content-range":"bytes 0-1/999999999"},c.LENGTH),
            (206,dict(h,**{"retry-after":"60"}),c.LENGTH)):
            with self.assertRaises(ValueError):c.range_identity(status,headers,n)
    def test_bounded_single_member(self):
        raw=gzip.compress(b"record")
        self.assertEqual(c.inflate(raw),b"record")
        for invalid in (raw+raw,raw[:-3],gzip.compress(b"x"*(c.MAX_RECORD+1))):
            with self.assertRaisesRegex(ValueError,"gzip member"):c.inflate(invalid)
    def test_header_repetition_preserved(self):
        first,h,b=c.headers(b"HTTP/1.1 200 OK\r\nLink: <a>\r\nLink: <b>\r\n\r\nbody")
        self.assertEqual(first,"HTTP/1.1 200 OK");self.assertEqual(h,{"link":["<a>","<b>"]})
        self.assertEqual(b,b"body")
        with self.assertRaises(ValueError):c.one(h,"link")
        with self.assertRaises(ValueError):c.headers(b"WARC/1.0\r\n invalid: 1\r\n\r\n")
if __name__=="__main__":unittest.main()
