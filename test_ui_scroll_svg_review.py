"""Supplemental review contracts: base colors are not visibility evidence."""
import unittest
from experiments.ui_scroll_svg_review import html_pair,reached,contrast_ratio
def layer(tag="DIV",background="rgba(0, 0, 0, 0)",**changes):
    return {"tag":tag,"cls":None,"color":"rgb(28, 41, 67)","background":background,"image":"none",
            "opacity":"1","blend":"normal","filter":"none","shadow":"none"}|changes
class ScrollSvgReviewTests(unittest.TestCase):
    def test_solid_ancestor_pair(self):
        self.assertGreater(html_pair({"trail":[layer("TD"),layer("HTML","rgb(255, 255, 255)")]}),10)
    def test_unsupported_paint_is_unresolved(self):
        self.assertIsNone(html_pair({"trail":[layer(opacity=".5"),layer("HTML","rgb(255, 255, 255)")]}))
        self.assertIsNone(html_pair({"trail":[layer(background="rgba(255, 255, 255, 0.5)"),layer("HTML","rgb(255, 255, 255)")]}))
        self.assertIsNone(html_pair({"trail":[layer("text"),layer("HTML","rgb(255, 255, 255)")]}))
    def test_scroll_needs_positive_points(self):
        self.assertTrue(reached({"kind":"scroll","state":"reachable","points":2,"visible":2}))
        self.assertFalse(reached({"kind":"scroll","state":"reachable","points":0,"visible":0}))
        self.assertFalse(reached({"kind":"scroll","state":"partially_reachable","points":2,"visible":1}))
        self.assertFalse(reached(None))
    def test_svg_known_pair(self):
        self.assertGreater(contrast_ratio((255,255,255),(110,96,235)),4.5)
if __name__=="__main__":unittest.main()

