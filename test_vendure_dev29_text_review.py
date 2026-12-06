"""Content projection and evidence-availability contracts."""
import unittest
from experiments import vendure_dev29_text_review as r

class ContentReviewTests(unittest.TestCase):
    def test_native_projection_preserves_exact_digest(self):
        data={"content":{"text":{"source":"main","word_count":17,"fingerprint_sha256":"f"*64},
            "h2":{"count":3},"images":{"count":5,"alt_missing":1}}}
        self.assertEqual(r.native_values(data),{"source":"main","words":17,"sha256":"f"*64,
            "h2_count":3,"image_count":5,"image_alt_missing":1})
    def test_missing_text_does_not_become_a_match(self):
        self.assertEqual(r.field_state("sha256",None,None),"unavailable")
        self.assertEqual(r.field_state("sha256",None,"a"*64),"different")
        self.assertEqual(r.field_state("sha256","a"*64,None),"different")
        self.assertEqual(r.field_state("sha256","a"*64,"a"*64),"match")
    def test_counts_require_same_type_and_value(self):
        self.assertEqual(r.field_state("words",0,0),"match")
        self.assertEqual(r.field_state("words",False,0),"different")
        self.assertEqual(r.field_state("words",12,13),"different")

if __name__=="__main__":unittest.main()
