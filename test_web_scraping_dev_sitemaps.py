"""No-network tests of sitemap inventory and fail-closed scope."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

OPTIONAL=all(importlib.util.find_spec(n) for n in ("scrapy","protego","lxml"))


@unittest.skipUnless(OPTIONAL,"optional independent scraper environment")
class SitemapInventoryTests(unittest.TestCase):
    def test_matrix_retains_valid_inventory_and_invalid_evidence(self):
        import httpx
        from experiments import web_scraping_dev_sitemaps as lab
        def map_xml(kind,child,urls):
            return ("<"+kind+">"+"".join("<"+child+"><loc>"+u+"</loc></"+child+">" for u in urls)+"</"+kind+">").encode()
        children=[lab.SEED+"sitemap-1.xml",lab.SEED+"sitemap-2.xml"]
        pages=[lab.SEED+"product/"+str(i) for i in range(6)]
        requests=[]
        def handler(req):
            url=str(req.url);requests.append(url)
            if url==lab.ROBOTS:
                return httpx.Response(200,text="User-agent: *\nDisallow: /robots-disallowed\nCrawl-delay: 2\nSitemap: "+lab.ROOT_MAP+"\nSitemap: "+lab.INDEX+"\n",headers={"content-type":"text/plain"})
            if url==lab.SEED:return httpx.Response(200,text='<a href="/other">Other</a>',headers={"content-type":"text/html"})
            if url==lab.INDEX:body=map_xml("sitemapindex","sitemap",children)
            elif url==lab.ROOT_MAP:body=b'\n<?xml version="1.0"?><urlset/>'
            elif url==children[0]:body=map_xml("urlset","url",pages[:3])
            elif url==children[1]:body=b'\n<?xml version="1.0"?>'+map_xml("urlset","url",pages[3:])
            else:raise AssertionError("unexpected network request")
            return httpx.Response(200,content=body,headers={"content-type":"application/xml"})
        client=httpx.Client
        with TemporaryDirectory() as d, patch.object(lab,"CHILDREN",2), patch.object(lab,"EXPECTED_PER_CHILD",3):
            root=Path(d)
            with patch("httpx.Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler),**kw)),patch("time.sleep"):
                result=lab.collect(root/"corpus")
            self.assertTrue(result["completed"])
            self.assertEqual(len(requests),6)
            self.assertFalse(set(requests)&set(pages))
            review=lab.replay(root/"corpus",root/"review")
            self.assertEqual(review["strict_valid_children"],1)
            self.assertEqual(review["strict_invalid_children"],1)
            self.assertEqual(review["whitespace_repair_diagnostic_entries"],3)
            self.assertTrue(review["edge_multiset_match"])
            self.assertEqual(review["strict_unique_page_urls"],3)
            self.assertEqual(review["missing_sitemap_page_candidates"],0)
            self.assertTrue(review["delay_enforced"])
            self.assertEqual(review["page_fetches"],1)

    def test_child_scope_rejects_foreign_query_and_recursion(self):
        from experiments import web_scraping_dev_sitemaps as lab
        for url in ("https://other.test/sitemap-1.xml",lab.INDEX,lab.ROOT_MAP,
                    lab.SEED+"sitemap-a.xml?token=x",lab.SEED+"sitemap/a/../x.xml",
                    "http://web-scraping.dev/sitemap-1.xml"):
            self.assertFalse(lab.child_map(url),url)
        self.assertTrue(lab.child_map(lab.SEED+"sitemap-1.xml"))
