"""Exact gradient bound and conservative refusal contracts."""
import unittest
from experiments.ui_incomplete_contrast import bound,GRADIENTS
def layer(color="rgb(182, 199, 216)",image="none",background="rgba(0, 0, 0, 0)",cls=None):
    return {"color":color,"image":image,"background":background,"cls":cls,"opacity":"1","blend":"normal","filter":"none","shadow":"none"}
class GradientBoundTests(unittest.TestCase):
    def test_reviewed_hero_and_prior_insufficient_color(self):
        image,bg=list(GRADIENTS)[2]
        hero=layer(image=image,background=bg)
        self.assertGreater(bound({"trail":[layer(),hero]}),5.4)
        self.assertLess(bound({"trail":[layer("rgb(145, 173, 190)"),hero]}),4.5)
    def test_unknown_paint_is_not_accepted(self):
        image,bg=list(GRADIENTS)[2];hero=layer(image=image,background=bg)
        self.assertIsNone(bound({"trail":[layer(),layer(image="linear-gradient(red,blue)")]}))
        self.assertIsNone(bound({"trail":[layer(background="rgba(255, 255, 255, 0.5)"),hero]}))
        self.assertIsNone(bound({"trail":[layer()|{"opacity":".5"},hero]}))
    def test_reviewed_overlay_is_composited(self):
        image,bg=list(GRADIENTS)[1];hero=layer(image=image,background=bg)
        base=layer("rgb(237, 240, 255)")
        overlay=layer("rgb(237, 240, 255)",background="rgba(255, 255, 255, 0.04)",cls="visual-ghost")
        self.assertLess(bound({"trail":[overlay,hero]}),bound({"trail":[base,hero]}))
if __name__=="__main__":unittest.main()

